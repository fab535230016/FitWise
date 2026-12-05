"""Antarmuka web untuk pipeline penyusun rencana latihan."""

from __future__ import annotations
import sys
import re
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.config import config, validate_config
from src.dialogue_state import (
    DISPLAY_FIELDS,
    FIELD_LABELS,
    REQUIRED_FIELDS,
    format_field,
)
from src.exercise_media import ringkasan_katalog
from src.verifikasi import ringkas_verifikasi
from web.feedback import FeedbackStore
from web.session import SessionStore


STATIC_DIR = Path(__file__).resolve().parent / "static"


KATEGORI_DOKUMEN = {
    "american_college_of_sports_medicine_position": "Prinsip preskripsi latihan beban",
    "ijerph-19-12710": "Cedera umum di pusat kebugaran",
    "fbioe-13-1560597": "Nyeri bahu",
    "s13102-025-01297-x": "Nyeri lutut",
    "jcm-10-03968-v2": "Nyeri siku",
    "journal.pone.0262023": "Cedera pergelangan kaki",
    "s10926-023-10124-4": "Nyeri punggung bawah",
    "fresc-6-1641054": "Nyeri lutut",
    "s11332-026-01650-8": "Perbedaan jenis kelamin",
    "fspor-06-1429789": "Istirahat antar-set",
    "s40279-022-01784-y": "Kedekatan dengan kegagalan otot",
    "fspor-06-1416690": "Cedera ligamen lutut (ACL)",
    "s41598-024-53283-x": "Nyeri pinggul",
    "s12891-023-06930-9": "Nyeri leher",
}


state: dict = {
    "store": None,
    "ready": False,
    "error": None,
    "chunks": 0,
    "feedback": None,
}


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None


class ResetRequest(BaseModel):
    session_id: str | None = None


class FeedbackRequest(BaseModel):
    session_id: str = Field(min_length=1)
    rating: str = Field(pattern="^(berguna|tidak_berguna)$")
    reason: str = Field(default="", max_length=500)
    profile: dict = Field(default_factory=dict)
    sources: list[str] = Field(default_factory=list)
    plan_excerpt: str = Field(default="", max_length=400)
    tampilkan: bool = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.RETRY_MAX_ATTEMPTS = config.RETRY_ATTEMPTS_INTERAKTIF
    config.RETRY_MAX_DELAY_SECONDS = config.RETRY_DELAY_INTERAKTIF_SECONDS
    print(
        f"Mode interaktif: percobaan ulang dibatasi "
        f"{config.RETRY_MAX_ATTEMPTS}x dengan jeda maksimum "
        f"{config.RETRY_MAX_DELAY_SECONDS:.0f} detik, agar pengguna tidak "
        f"menunggu terlalu lama. Evaluasi tetap memakai anggaran penuh."
    )

    for warning in validate_config():
        print(f"Peringatan: {warning}")

    if state["feedback"] is None:
        state["feedback"] = FeedbackStore(config.FEEDBACK_PATH)

    if state["store"] is None:
        try:
            warm_up()
            state["store"] = SessionStore(default_pipeline_factory)
            print(f"Siap. Basis pengetahuan memuat {state['chunks']} potongan.")
        except Exception as e:
            state["error"] = str(e)
            print(f"Gagal menyiapkan retriever: {e}")
    yield


def warm_up() -> None:
    """Muat model embedding dan hitung isi basis pengetahuan satu kali di awal."""
    from src.retriever import Retriever

    retriever = Retriever()
    retriever._ensure_model_loaded()
    state["retriever"] = retriever
    state["chunks"] = retriever.collection_count()
    state["ready"] = True


def default_pipeline_factory():
    from src.pipeline import TrainingPlanPipeline

    return TrainingPlanPipeline(retriever=state["retriever"])


app = FastAPI(title="FitWise", lifespan=lifespan)


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


def _berkas_kb(nama: str) -> Path:
    folder = Path(config.KNOWLEDGE_BASE_DIR).resolve()
    berkas = (folder / Path(nama).name).resolve()
    if berkas.parent != folder or berkas.suffix.lower() != ".pdf" or not berkas.is_file():
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")
    return berkas


@app.get("/api/dokumen/{nama}")
def dokumen_pdf(nama: str):
    return FileResponse(_berkas_kb(nama), media_type="application/pdf")


def _normal_teks(teks: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (teks or "").lower()).strip()


@lru_cache(maxsize=32)
def _teks_halaman(nama: str) -> tuple[str, ...]:
    from pypdf import PdfReader
    try:
        pembaca = PdfReader(str(_berkas_kb(nama)))
        return tuple(_normal_teks(h.extract_text() or "") for h in pembaca.pages)
    except Exception:
        return ()


def halaman_chunk(nama: str, chunk: str) -> int | None:
    """Nomor halaman (mulai 1) tempat chunk berada, dicari dari potongan awal dan tengah teks chunk."""
    halaman = _teks_halaman(nama)
    teks = _normal_teks(chunk)
    if not halaman or len(teks) < 20:
        return None
    tengah = len(teks) // 2
    for potongan in (teks[:80], teks[tengah:tengah + 60], teks[-60:]):
        for i, isi in enumerate(halaman):
            if potongan and potongan in isi:
                return i + 1
    return None


@app.get("/api/health")
def health() -> dict:
    return {
        "ready": state["ready"],
        "chunks": state["chunks"],
        "error": state["error"],
        "sessions": state["store"].count() if state["store"] else 0,
    }


@app.get("/api/knowledge-base")
def knowledge_base():
    """Ringkasan isi basis pengetahuan untuk bagian sumber pada halaman."""
    if not state["ready"]:
        return JSONResponse(status_code=503, content={"error": "Sistem belum siap."})

    dokumen = state["retriever"].describe_documents()
    for d in dokumen:
        d["kategori"] = kategori(d["source"])
    return {
        "documents": dokumen,
        "total_documents": len(dokumen),
        "total_chunks": sum(d["num_chunks"] for d in dokumen),
        "total_characters": sum(d["characters"] for d in dokumen),
    }


def kategori(source: str) -> str:
    nama = source.rsplit(".", 1)[0]
    for kunci, label in KATEGORI_DOKUMEN.items():
        if kunci in nama:
            return label
    return "Dokumen pendukung"


@app.get("/api/katalog-gerakan")
def katalog_gerakan():
    """Ringkasan katalog ilustrasi gerakan beserta rujukan lisensinya."""
    return ringkasan_katalog()


@app.post("/api/chat")
def chat(request: ChatRequest):
    if state["store"] is None:
        return JSONResponse(
            status_code=503,
            content={"error": state["error"] or "Sistem belum siap."},
        )

    session = state["store"].get_or_create(request.session_id)

    with session.lock:
        try:
            result = session.pipeline.run(request.message.strip())
        except Exception as e:
            filled = [
                f for f in REQUIRED_FIELDS
                if session.pipeline.profile.get(f) is not None
            ]
            return JSONResponse(
                status_code=502,
                content={
                    "session_id": session.session_id,
                    "error": str(e),
                    "filled_fields": len(filled),
                    "total_fields": len(REQUIRED_FIELDS),
                    "profile": profile_rows(session.pipeline.profile),
                },
            )

    plan_ready = result.status == "rencana_siap"
    return {
        "session_id": session.session_id,
        "status": result.status,
        "has_plan": plan_ready or result.status == "jawaban_lanjutan",
        "message": result.message,
        "plan": result.plan,
        "profile": profile_rows(result.extracted_profile),
        "sources": result.retrieved_sources,
        "citations": result.citations,
        "retrieval": retrieval_rows(result.retrieved_documents),
        "grounding": {
            "marked_sentences": result.marked_sentences,
            "total_sentences": result.total_sentences,
        },
        "revision_attempts": result.revision_attempts,
        "compliance": result.compliance,
        "warnings": result.warnings,
        "exercises": [e.to_dict() for e in result.exercises],
        "verifikasi": getattr(result, "verifikasi", []),
        "pemeriksaan_sitasi": getattr(result, "pemeriksaan_sitasi", {}) or {},
        "ringkasan_verifikasi": ringkas_verifikasi(getattr(result, "verifikasi", [])),
    }


def profile_rows(profile: dict) -> list[dict]:
    """Baris profil untuk panel antarmuka.

    Slot opsional ikut dikirim supaya pengguna melihat apa lagi yang bisa
    disebutkan, dan ditandai lewat "wajib" agar bilah kemajuan hanya menghitung
    slot yang benar-benar menahan penyusunan rencana.
    """
    return [
        {
            "label": FIELD_LABELS[field],
            "value": format_field(profile, field),
            "wajib": field in REQUIRED_FIELDS,
        }
        for field in DISPLAY_FIELDS
    ]


def retrieval_rows(documents, preview_chars: int = 220) -> list[dict]:
    """Rangkum dokumen terambil beserta potongan yang memicunya."""
    rows = []
    for number, doc in enumerate(documents, start=1):
        rows.append({
            "marker": f"S{number}",
            "source": doc.source,
            "is_core": doc.is_core,
            "best_distance": (
                None if doc.best_distance is None else round(doc.best_distance, 4)
            ),
            "num_chunks": doc.num_chunks,
            "num_hit_chunks": doc.num_hit_chunks,
            "jalur": getattr(doc, "jalur", ""),
            "hit_previews": [
                chunk[:preview_chars].strip() for chunk in doc.hit_chunks[:3]
            ],
            "hit_pages": halaman_potongan(doc.source, doc.hit_chunks),
        })
    return rows


def halaman_potongan(source: str, chunks: list[str], batas: int = 3) -> list[dict]:
    """Halaman PDF untuk potongan teratas, satu entri per halaman, beserta teks untuk penanda stabilo."""
    hasil, terpakai = [], set()
    for chunk in chunks:
        try:
            nomor = halaman_chunk(source, chunk)
        except HTTPException:
            nomor = None
        if nomor is None or nomor in terpakai:
            continue
        terpakai.add(nomor)
        hasil.append({"halaman": nomor, "sorot": chunk[:600]})
        if len(hasil) >= batas:
            break
    return hasil


@app.post("/api/reset")
def reset(request: ResetRequest):
    if state["store"] is None:
        return JSONResponse(status_code=503, content={"error": "Sistem belum siap."})

    session = state["store"].reset(request.session_id)
    return {"session_id": session.session_id, "status": "reset"}


@app.post("/api/feedback")
def feedback(request: FeedbackRequest):
    if state["feedback"] is None:
        return JSONResponse(status_code=503, content={"error": "Sistem belum siap."})

    entry = state["feedback"].record(
        session_id=request.session_id,
        rating=request.rating,
        reason=request.reason,
        profile=request.profile,
        sources=request.sources,
        plan_excerpt=request.plan_excerpt,
        tampilkan=request.tampilkan,
    )
    return {"status": "tersimpan", "waktu": entry["waktu"]}


@app.get("/api/feedback/summary")
def feedback_summary():
    if state["feedback"] is None:
        return JSONResponse(status_code=503, content={"error": "Sistem belum siap."})
    return state["feedback"].summary()


@app.get("/api/ulasan")
def ulasan(batas: int = Query(6, ge=1, le=50), lewati: int = Query(0, ge=0)):
    if state["feedback"] is None:
        return JSONResponse(status_code=503, content={"error": "Sistem belum siap."})
    store = state["feedback"]
    return {"ringkasan": store.summary(), **store.public_reviews(batas, lewati)}


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
