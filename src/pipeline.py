"""Orkestrasi alur lengkap sistem: dialogue analyzer, retrieval, plan generator, compliance checker."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from src.retriever import (
    Retriever,
    RetrievedDocument,
    format_full_documents_for_prompt,
)
from src.citations import build_citation_map, count_sentences_with_marker, koreksi_penanda_gerakan
from src import verifikasi_sitasi
from src.config import config
from src.exercise_media import ExerciseMedia, kumpulkan_media
from src.verifikasi import verifikasi_penanda
from src.generator import (
    analyze_dialogue,
    generate_plan,
    check_compliance,
    regenerate_plan_with_feedback,
    answer_followup,
    nilai_sitasi,
    perbaiki_sitasi_rencana,
)
from src.dialogue_state import (
    INITIAL_PROFILE,
    merge_profile,
    get_missing_fields,
    build_clarifying_question,
    build_confirmation_question,
    build_profile_summary,
    is_affirmative,
    is_negative,
)


@dataclass
class PipelineResult:
    user_message: str
    status: str
    extracted_profile: dict
    message: str | None = None
    retrieved_sources: list[str] = field(default_factory=list)
    retrieved_documents: list[RetrievedDocument] = field(default_factory=list)
    plan: str = ""
    compliance: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    citations: list[dict] = field(default_factory=list)
    marked_sentences: int = 0
    total_sentences: int = 0
    revision_attempts: int = 0
    exercises: list[ExerciseMedia] = field(default_factory=list)
    verifikasi: list[dict] = field(default_factory=list)
    koreksi_penanda: list[dict] = field(default_factory=list)
    pemeriksaan_sitasi: dict = field(default_factory=dict)


def hitung_hari_latihan(teks: str) -> int:
    """Jumlah hari latihan pada jadwal mingguan, dihitung dari baris "Hari N, ...: gerakan"."""
    jumlah = 0
    for baris in (teks or "").split("\n"):
        m = re.match(r"\s*Hari\s+(\d+(?:\s*(?:,|dan)\s*(?:Hari\s+)?\d+)*)\s*(?:,[^:]*)?:\s*\S", baris, re.I)
        if m:
            jumlah += len(re.findall(r"\d+", m.group(1)))
    return jumlah


class TrainingPlanPipeline:
    """Alur utama sistem, dengan seluruh ketergantungan Gemini disuntikkan lewat konstruktor agar dapat diuji secara luring."""

    def __init__(
        self,
        retriever: Retriever | None = None,
        *,
        analyze_fn: Callable[..., dict] = analyze_dialogue,
        generate_fn: Callable[[dict, str], str] = generate_plan,
        compliance_fn: Callable[[str, dict], dict] = check_compliance,
        revise_fn: Callable[[dict, str, str, list], str] = regenerate_plan_with_feedback,
        citation_judge_fn: Callable[[str, str], dict] | None = nilai_sitasi,
        citation_revise_fn: Callable[[dict, str, str, list], str] = perbaiki_sitasi_rencana,
        followup_fn: Callable[[dict, str, str, str], str] = answer_followup,
        media_fn: Callable[[str], list[ExerciseMedia]] = kumpulkan_media,
        verify_fn: Callable[..., list[dict]] | None = verifikasi_penanda,
    ):
        self.retriever = retriever or Retriever()
        self._analyze = analyze_fn
        self._generate = generate_fn
        self._check_compliance = compliance_fn
        self._revise = revise_fn
        self._judge_sitasi = citation_judge_fn
        self._revise_sitasi = citation_revise_fn
        self._followup = followup_fn
        self._media = media_fn
        self._verify = verify_fn
        self.profile: dict = dict(INITIAL_PROFILE)
        self.plan_ready: bool = False
        self.awaiting_confirmation: bool = False
        self.last_context: str = ""
        self.last_plan: str = ""
        self.last_documents: list[RetrievedDocument] = []

    def reset(self) -> None:
        self.profile = dict(INITIAL_PROFILE)
        self.plan_ready = False
        self.awaiting_confirmation = False
        self.last_context = ""
        self.last_plan = ""
        self.last_documents = []

    def run(self, user_message: str) -> PipelineResult:
        if self.awaiting_confirmation and is_affirmative(user_message):
            di_luar = self._tolak_bila_di_luar_cakupan(user_message)
            if di_luar is not None:
                return di_luar
            self.awaiting_confirmation = False
            return self._build_plan(user_message)

        extracted = self._analyze(
            user_message,
            current_riwayat_cedera=self.profile.get("riwayat_cedera"),
        )

        profile_before = dict(self.profile)
        self.profile = merge_profile(self.profile, extracted)
        profile_changed = self.profile != profile_before

        di_luar = self._tolak_bila_di_luar_cakupan(user_message)
        if di_luar is not None:
            return di_luar

        missing = get_missing_fields(self.profile)
        if missing:
            self.awaiting_confirmation = False
            return PipelineResult(
                user_message=user_message,
                status="butuh_info",
                extracted_profile=self.profile,
                message=build_clarifying_question(self.profile, missing),
            )

        if self.awaiting_confirmation:
            if profile_changed:
                return PipelineResult(
                    user_message=user_message,
                    status="butuh_konfirmasi",
                    extracted_profile=self.profile,
                    message=(
                        "Sudah aku perbaiki. Sekarang jadi begini:\n\n"
                        f"{build_profile_summary(self.profile)}\n\n"
                        "Sudah benar? Kalau sudah, bilang 'ya' atau 'lanjut'."
                    ),
                )
            if is_negative(user_message):
                return PipelineResult(
                    user_message=user_message,
                    status="butuh_konfirmasi",
                    extracted_profile=self.profile,
                    message=(
                        "Baik, bagian mana yang perlu diperbaiki? Sebutkan saja "
                        "nilai yang benar, misalnya \"frekuensinya 4 hari\" atau "
                        "\"levelnya menengah\"."
                    ),
                )
            return PipelineResult(
                user_message=user_message,
                status="butuh_konfirmasi",
                extracted_profile=self.profile,
                message=(
                    "Maaf, aku belum menangkap maksudnya. Kalau data di atas "
                    "sudah benar, bilang 'ya'. Kalau ada yang keliru, sebutkan "
                    "nilai yang benar."
                ),
            )

        if not self.plan_ready:
            self.awaiting_confirmation = True
            return PipelineResult(
                user_message=user_message,
                status="butuh_konfirmasi",
                extracted_profile=self.profile,
                message=build_confirmation_question(self.profile),
            )

        if self.plan_ready and not profile_changed:
            answer = self._followup(
                self.profile, self.last_context, self.last_plan, user_message
            )
            answer, koreksi = koreksi_penanda_gerakan(
                answer, self.last_documents, config.MOVEMENT_DOCUMENT_KEYWORDS
            )
            peringatan: list[str] = []
            answer, _ = self._periksa_sitasi(
                answer, self.last_context, self.last_documents, {}, peringatan, boleh_revisi=False
            )
            sources = [d.source for d in self.last_documents]
            marked, total = count_sentences_with_marker(answer, sources)
            verifikasi = self._verifikasi_penanda(answer, self.last_documents, peringatan)
            return PipelineResult(
                user_message=user_message,
                status="jawaban_lanjutan",
                extracted_profile=self.profile,
                message=answer,
                retrieved_sources=sources,
                retrieved_documents=self.last_documents,
                citations=build_citation_map(answer, sources),
                marked_sentences=marked,
                total_sentences=total,
                exercises=self._media(answer),
                warnings=peringatan,
                verifikasi=verifikasi,
                koreksi_penanda=koreksi,
            )

        self.awaiting_confirmation = True
        return PipelineResult(
            user_message=user_message,
            status="butuh_konfirmasi",
            extracted_profile=self.profile,
            message=(
                "Profilnya berubah. Sekarang jadi begini:\n\n"
                f"{build_profile_summary(self.profile)}\n\n"
                "Sudah benar? Kalau sudah, bilang 'ya' supaya aku susun ulang "
                "rencananya."
            ),
        )

    def _tolak_bila_di_luar_cakupan(self, user_message: str):
        usia = self.profile.get("usia")
        if not isinstance(usia, int) or usia >= config.USIA_MINIMUM:
            return None
        self.awaiting_confirmation = False
        return PipelineResult(
            user_message=user_message,
            status="di_luar_cakupan",
            extracted_profile=self.profile,
            message=(
                f"Maaf, FitWise dibatasi untuk pengguna berusia "
                f"{config.USIA_MINIMUM} tahun ke atas. Latihan beban untuk "
                "usia di bawah itu punya pedoman tersendiri yang belum "
                "tercakup di basis literatur sistem ini, dan sebaiknya "
                "disusun serta diawasi langsung oleh pelatih atau tenaga "
                "kesehatan yang kompeten."
            ),
        )

    def _build_plan(self, user_message: str) -> PipelineResult:
        warnings: list[str] = []
        query = self._build_retrieval_query(self.profile)
        info_jalur = None
        if config.RETRIEVAL_MODE == "tiga_jalur" and hasattr(self.retriever, "retrieve_three_lanes"):
            retrieved_docs, info_jalur = self.retriever.retrieve_three_lanes(self.profile, query)
        else:
            retrieved_docs = self.retriever.retrieve_full_documents(query)

        if not retrieved_docs:
            return PipelineResult(
                user_message=user_message,
                status="konteks_kosong",
                extracted_profile=self.profile,
                message=(
                    "Maaf, belum ada dokumen yang bisa dijadikan dasar untuk "
                    "menyusun rencana. Basis pengetahuan sepertinya masih kosong "
                    "atau belum terindeks."
                ),
                warnings=[
                    "Tidak ada dokumen relevan di knowledge base. Jalankan "
                    "ingest.py terlebih dahulu, atau periksa apakah pertanyaan "
                    "sesuai cakupan topik basis pengetahuan."
                ],
            )

        context = format_full_documents_for_prompt(retrieved_docs)

        if info_jalur is not None:
            if info_jalur.dokumen_tanpa_jalur:
                warnings.append(
                    "Dokumen berikut belum dipetakan ke jalur retrieval mana pun "
                    "sehingga tidak dipakai: " + ", ".join(info_jalur.dokumen_tanpa_jalur)
                    + ". Tambahkan kata kunci nama filenya di config.py."
                )
            if info_jalur.cedera_tanpa_dokumen:
                daftar = ", ".join(info_jalur.cedera_tanpa_dokumen)
                warnings.append(
                    f"Belum ada literatur khusus di basis pengetahuan untuk cedera: {daftar}."
                )
                context += (
                    "\n\n---\n\n[Catatan sistem, bukan sumber]\n"
                    f"Basis pengetahuan belum memuat literatur khusus untuk cedera berikut: {daftar}. "
                    "Untuk cedera tersebut, jangan menyusun modifikasi spesifik di luar prinsip "
                    "keamanan umum yang ada pada sumber di atas. Sampaikan bahwa literatur "
                    "khususnya belum tersedia dan sarankan pengguna berkonsultasi dengan tenaga "
                    "kesehatan."
                )

        plan = self._generate(self.profile, context)

        constraints = {"riwayat_cedera": self.profile.get("riwayat_cedera") or []}
        compliance = self._check_compliance(plan, constraints)

        revisions = 0
        while (
            not compliance.get("patuh", True)
            and revisions < config.COMPLIANCE_MAX_REVISIONS
        ):
            violations = compliance.get("pelanggaran") or []
            plan = self._revise(self.profile, context, plan, violations)
            revisions += 1
            compliance = self._check_compliance(plan, constraints)

        if not compliance.get("patuh", True):
            warnings.append(
                f"Rencana masih melanggar constraint setelah {revisions} kali "
                f"penyusunan ulang: {compliance.get('pelanggaran')}"
            )
        elif revisions:
            warnings.append(
                f"Rencana disusun ulang {revisions} kali untuk memenuhi batasan "
                f"riwayat cedera."
            )

        plan, koreksi = koreksi_penanda_gerakan(
            plan, retrieved_docs, config.MOVEMENT_DOCUMENT_KEYWORDS
        )
        plan, pemeriksaan = self._periksa_sitasi(plan, context, retrieved_docs, constraints, warnings)
        sources = [d.source for d in retrieved_docs]
        marked, total = count_sentences_with_marker(plan, sources)

        exercises = self._media(plan)
        verifikasi = self._verifikasi_penanda(plan, retrieved_docs, warnings)

        self.plan_ready = True
        self.last_context = context
        self.last_plan = plan
        self.last_documents = retrieved_docs

        return PipelineResult(
            user_message=user_message,
            status="rencana_siap",
            extracted_profile=self.profile,
            retrieved_sources=[d.source for d in retrieved_docs],
            retrieved_documents=retrieved_docs,
            plan=plan,
            koreksi_penanda=koreksi,
            pemeriksaan_sitasi=pemeriksaan,
            compliance=compliance,
            warnings=warnings,
            citations=build_citation_map(plan, sources),
            marked_sentences=marked,
            total_sentences=total,
            revision_attempts=revisions,
            exercises=exercises,
            verifikasi=verifikasi,
        )

    @staticmethod
    def _build_retrieval_query(profile: dict) -> str:
        parts = [profile.get("tujuan_latihan", "")]
        cedera = profile.get("riwayat_cedera") or []
        if cedera:
            parts.append("cedera: " + ", ".join(cedera))
        level = profile.get("level_pengalaman")
        if level and level != "tidak_disebutkan":
            parts.append(f"level {level}")
        usia = profile.get("usia")
        if isinstance(usia, int) and usia >= 60:
            parts.append("lansia usia lanjut")
        return " ".join(p for p in parts if p)

    def _periksa_sitasi(self, plan: str, context: str, documents, constraints: dict,
                        warnings: list[str], boleh_revisi: bool = True) -> tuple[str, dict]:
        """Periksa sitasi sebelum rencana ditampilkan, lalu perbaiki yang tidak didukung dokumen."""
        if (not config.SITASI_PERIKSA_AKTIF or self._judge_sitasi is None
                or not isinstance(self.retriever, Retriever)):
            return plan, {}
        try:
            segmen = verifikasi_sitasi.periksa_sitasi(plan, documents, self.retriever, self._judge_sitasi)
            awal = verifikasi_sitasi.ringkas(segmen)
            revisi = 0
            batas = config.SITASI_MAKS_REVISI if boleh_revisi else 0
            while verifikasi_sitasi.masalah(segmen) and revisi < batas:
                calon = self._revise_sitasi(self.profile, context, plan, verifikasi_sitasi.masalah(segmen))
                revisi += 1
                if hitung_hari_latihan(calon) < hitung_hari_latihan(plan):
                    warnings.append("Perbaikan sitasi dibatalkan karena mengurangi jumlah hari latihan.")
                    break
                if not self._check_compliance(calon, constraints).get("patuh", True):
                    warnings.append("Perbaikan sitasi dibatalkan karena melanggar batasan riwayat cedera.")
                    break
                calon, _ = koreksi_penanda_gerakan(calon, documents, config.MOVEMENT_DOCUMENT_KEYWORDS)
                plan = calon
                segmen = verifikasi_sitasi.periksa_sitasi(plan, documents, self.retriever, self._judge_sitasi)
            akhir = verifikasi_sitasi.ringkas(segmen)
            plan = verifikasi_sitasi.selesaikan(plan, segmen)
            if akhir["tidak_didukung"]:
                warnings.append(
                    f"{akhir['tidak_didukung']} bagian rencana tidak ditemukan dukungannya pada dokumen, "
                    f"sehingga penanda sumbernya tidak ditampilkan."
                )
            return plan, {
                "awal": awal,
                "akhir": akhir,
                "revisi": revisi,
                "segmen": [
                    {"bagian": s.teks, "penanda": s.nomor, "dipindah_ke": s.nomor_baru,
                     "putusan": s.putusan, "alasan": s.alasan}
                    for s in segmen
                ],
            }
        except Exception as e:
            warnings.append(f"Pemeriksaan sitasi gagal dijalankan: {e}")
            return plan, {}

    def _verifikasi_penanda(self, teks: str, documents, warnings: list[str]) -> list[dict]:
        if self._verify is None or not hasattr(self.retriever, "chunk_vectors"):
            return []
        try:
            return self._verify(teks, documents, self.retriever)
        except Exception as e:
            warnings.append(f"Verifikasi penanda sumber gagal dijalankan: {e}")
            return []
