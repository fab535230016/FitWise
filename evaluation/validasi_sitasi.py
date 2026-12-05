"""Validasi sitasi per kalimat: judge LLM menilai apakah setiap kalimat bertanda didukung oleh dokumen yang dirujuknya.

Pemakaian:
    python -m evaluation.validasi_sitasi
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import config

FOLDER = Path(__file__).resolve().parent / "results"
MASUKAN = FOLDER / "ragas_eval_results.json"
KELUARAN = FOLDER / "validasi_sitasi.json"
SAMPEL_MANUAL = FOLDER / "validasi_sitasi_sampel_manual.csv"
LENGAN = "rag"
JUMLAH_CHUNK = 8
JUMLAH_CHUNK_LEKSIKAL = 4
JEDA_DETIK = 5
JUMLAH_SAMPEL_MANUAL = 30
BENIH = 42
PUTUSAN = ("TIDAK_DIDUKUNG", "SEBAGIAN", "DIDUKUNG")
TANPA_SUMBER = "SUMBER_TIDAK_ADA"

PROMPT = """Kamu adalah penilai sitasi ilmiah. Nilai apakah BAGIAN YANG DINILAI didukung oleh KUTIPAN dari dokumen sumber yang dirujuk bagian tersebut.

Kriteria:
- DIDUKUNG: seluruh isi faktual bagian yang dinilai, termasuk angka, nama gerakan, dan anjuran, tertulis atau dinyatakan langsung pada kutipan.
- SEBAGIAN: sebagian isi bagian yang dinilai didukung kutipan, tetapi ada angka, nama gerakan, atau anjuran yang tidak terdapat pada kutipan.
- TIDAK_DIDUKUNG: isi bagian yang dinilai tidak terdapat pada kutipan atau bertentangan dengan kutipan.

Nilai HANYA berdasarkan kutipan, jangan memakai pengetahuan umum. Kutipan berbahasa Inggris dan teks berbahasa Indonesia, sehingga yang dinilai adalah kesamaan maknanya.
KALIMAT LENGKAP hanya disertakan agar maksud bagian yang dinilai jelas. Bagian kalimat di luar BAGIAN YANG DINILAI dirujuk ke sumber lain dan TIDAK ikut dinilai.

BAGIAN YANG DINILAI:
{kalimat}

KALIMAT LENGKAP:
{kalimat_utuh}

KUTIPAN DARI {sumber}:
{kutipan}

Jawab HANYA dengan JSON satu baris: {{"putusan": "DIDUKUNG" atau "SEBAGIAN" atau "TIDAK_DIDUKUNG", "alasan": "<satu kalimat>"}}"""


class KuotaHarianHabis(Exception):
    """Kuota harian model habis, penilaian dilanjutkan pada run berikutnya."""


def sidik_masukan(data: dict) -> str:
    sidik = data.get("konfigurasi", {}).get("sidik_kode", {}).get("sha256", "")
    return f"{sidik}|{data.get('dijalankan_pada', '')}"


def kunci(skenario: str, kalimat: str, penanda: str) -> str:
    return hashlib.sha256(f"{skenario}|{penanda}|{kalimat}".encode("utf-8")).hexdigest()[:16]


def muat_lama(sidik: str) -> dict[str, dict]:
    if not KELUARAN.exists():
        return {}
    try:
        lama = json.loads(KELUARAN.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    if lama.get("sidik_masukan") != sidik:
        return {}
    return {
        b["kunci"]: b for b in lama.get("penilaian", [])
        if b.get("putusan") in PUTUSAN or b.get("putusan") == TANPA_SUMBER
    }


def normalkan(vektor) -> np.ndarray:
    v = np.asarray(vektor, dtype=float)
    panjang = np.linalg.norm(v)
    return v / panjang if panjang else v


def kutipan_teratas(retriever, sumber: str, vektor: np.ndarray, teks: str = "") -> list[tuple[int, str]]:
    pasangan = retriever.chunk_vectors(sumber)
    if not pasangan:
        return []
    matriks = np.array([normalkan(v) for _, v in pasangan])
    skor = matriks @ vektor
    terpilih = {int(i) for i in np.argsort(-skor)[:JUMLAH_CHUNK]}
    if teks:
        from src.verifikasi_sitasi import _skor_leksikal
        leksikal = sorted(
            ((_skor_leksikal(t, teks), i) for i, (t, _) in enumerate(pasangan) if i not in terpilih),
            reverse=True,
        )
        terpilih |= {i for s, i in leksikal[:JUMLAH_CHUNK_LEKSIKAL] if s > 0}
    return [(i, pasangan[i][0]) for i in sorted(terpilih)]


def teks_jawaban(konten) -> str:
    if isinstance(konten, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in konten)
    return str(konten or "")


def urai(jawaban: str) -> dict:
    cocok = re.search(r"\{.*\}", jawaban, re.S)
    try:
        isi = json.loads(cocok.group(0)) if cocok else {}
    except ValueError:
        isi = {}
    putusan = str(isi.get("putusan", "")).strip().upper().replace(" ", "_")
    if putusan not in PUTUSAN:
        ditemukan = [p for p in PUTUSAN if p in jawaban.upper().replace(" ", "_")]
        putusan = ditemukan[0] if ditemukan else None
    alasan = str(isi.get("alasan", "")).strip() or jawaban.strip()[:300]
    return {"putusan": putusan, "alasan": alasan}


def seperti_nama_gerakan(teks: str) -> bool:
    from src.citations import _seperti_nama_gerakan
    return _seperti_nama_gerakan(re.sub(r"[.\s]+$", "", teks or ""))


def nilai_nama_gerakan(retriever, sumber: str, nama: str) -> dict:
    """Nama gerakan dinilai sama seperti pada pipeline: didukung bila namanya tercantum pada dokumen yang dirujuk."""
    from src.citations import _jumlah_muncul, _normal
    nama = re.sub(r"[.\s]+$", "", nama)
    potongan = [t for t, _ in retriever.chunk_vectors(sumber)]
    cocok = [(i, t) for i, t in enumerate(potongan) if _jumlah_muncul(nama, _normal(t))]
    if cocok:
        return {"putusan": "DIDUKUNG", "alasan": "Nama gerakan tercantum pada dokumen yang dirujuk.",
                "metode": "pencocokan_nama", "kutipan": [{"chunk_index": i, "teks": t} for i, t in cocok[:2]]}
    return {"putusan": "TIDAK_DIDUKUNG", "alasan": "Nama gerakan tidak tercantum pada dokumen yang dirujuk.",
            "metode": "pencocokan_nama", "kutipan": []}


def nilai(llm, kalimat: str, sumber: str, kutipan: list[tuple[int, str]], kalimat_utuh: str = "") -> dict:
    teks = "\n\n".join(f"[chunk {i}]\n{t}" for i, t in kutipan)
    pesan = PROMPT.format(kalimat=kalimat, kalimat_utuh=kalimat_utuh or kalimat, sumber=sumber, kutipan=teks)
    for percobaan in range(config.RETRY_MAX_ATTEMPTS):
        try:
            return urai(teks_jawaban(llm.invoke(pesan).content))
        except Exception as e:
            if "perday" in str(e).lower().replace(" ", ""):
                raise KuotaHarianHabis(str(e)) from e
            tunggu = min(config.RETRY_BASE_DELAY_SECONDS * 2 ** percobaan, config.RETRY_MAX_DELAY_SECONDS)
            print(f"    [warn] {type(e).__name__}: diulang dalam {tunggu:.0f} detik")
            time.sleep(tunggu)
    return {"putusan": None, "alasan": "gagal dinilai"}


def ringkas(penilaian: list[dict]) -> dict:
    dinilai = [b for b in penilaian if b.get("putusan")]
    n = len(dinilai)
    hitung = Counter(b["putusan"] for b in dinilai)
    per_sumber: dict[str, Counter] = defaultdict(Counter)
    silang: dict[str, Counter] = defaultdict(Counter)
    for b in dinilai:
        per_sumber[b.get("sumber") or "-"][b["putusan"]] += 1
        if b["putusan"] in PUTUSAN:
            label = "paling_mirip" if b.get("kosinus_paling_mirip") else "bukan_paling_mirip"
            silang[label][b["putusan"]] += 1
    return {
        "jumlah_penanda": len(penilaian),
        "jumlah_dinilai": n,
        "jumlah_gagal_dinilai": len(penilaian) - n,
        "jumlah_per_putusan": dict(hitung),
        "proporsi_didukung": round(hitung["DIDUKUNG"] / n, 4) if n else None,
        "proporsi_minimal_sebagian": round((hitung["DIDUKUNG"] + hitung["SEBAGIAN"]) / n, 4) if n else None,
        "kosinus_vs_judge": {k: dict(v) for k, v in silang.items()},
        "per_metode": {m: dict(Counter(b["putusan"] for b in dinilai if b.get("metode", "judge_llm") == m))
                       for m in sorted({b.get("metode", "judge_llm") for b in dinilai})},
        "per_sumber": {k: dict(v) for k, v in sorted(per_sumber.items())},
    }


def gabung(penilaian: list[dict], selesai: dict[str, dict]) -> list[dict]:
    sudah = {b["kunci"] for b in penilaian}
    return penilaian + [b for k, b in selesai.items() if k not in sudah]


def simpan(sidik: str, judge: str, penilaian: list[dict], tuntas: bool) -> None:
    KELUARAN.write_text(json.dumps({
        "dijalankan_pada": datetime.now().isoformat(timespec="seconds"),
        "sidik_masukan": sidik,
        "lengan": LENGAN,
        "model_penilai": judge,
        "jumlah_chunk_kosinus": JUMLAH_CHUNK,
        "jumlah_chunk_leksikal_maksimal": JUMLAH_CHUNK_LEKSIKAL,
        "tuntas": tuntas,
        "ringkasan": ringkas(penilaian),
        "penilaian": penilaian,
    }, ensure_ascii=False, indent=2), encoding="utf-8")


def tulis_sampel_manual(penilaian: list[dict]) -> None:
    if SAMPEL_MANUAL.exists():
        print(f"{SAMPEL_MANUAL.name} sudah ada dan tidak ditimpa, supaya isian manualnya aman.")
        return
    kandidat = [b for b in penilaian if b.get("putusan") in PUTUSAN]
    sampel = random.Random(BENIH).sample(kandidat, min(JUMLAH_SAMPEL_MANUAL, len(kandidat)))
    with open(SAMPEL_MANUAL, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["no", "skenario", "penanda", "sumber", "bagian_dinilai", "kalimat_lengkap", "kutipan",
                    "putusan_llm", "alasan_llm", "putusan_manual", "catatan"])
        for i, b in enumerate(sampel, start=1):
            kutipan = "\n\n".join(f"[chunk {c['chunk_index']}] {c['teks']}" for c in b.get("kutipan", []))
            w.writerow([i, b["skenario"], b["penanda"], b["sumber"], b["kalimat"], b.get("kalimat_utuh", ""), kutipan,
                        b["putusan"], b["alasan"], "", ""])
    print(f"Sampel {len(sampel)} penanda untuk pengecekan manual: {SAMPEL_MANUAL}")


def main() -> None:
    if not MASUKAN.exists():
        print(f"{MASUKAN.name} belum ada. Jalankan evaluation.run_eval terlebih dahulu.")
        return
    data = json.loads(MASUKAN.read_text(encoding="utf-8"))
    sidik = sidik_masukan(data)
    selesai = muat_lama(sidik)
    daftar = [
        (h["scenario_id"], v)
        for h in data.get("hasil", [])
        for v in (h.get("arms", {}).get(LENGAN, {}).get("verifikasi_penanda") or [])
    ]
    print(f"{len(daftar)} penanda dari {len(data.get('hasil', []))} skenario, "
          f"{len(selesai)} sudah dinilai pada run sebelumnya.")
    if not daftar:
        return

    judge = config.EVAL_JUDGE_MODEL or config.GEMINI_MODEL
    llm = None
    retriever = None
    penilaian: list[dict] = []
    try:
        for nomor, (skenario, v) in enumerate(daftar, start=1):
            k = kunci(skenario, v.get("kalimat", ""), v.get("penanda", ""))
            if k in selesai:
                penilaian.append(selesai[k])
                continue
            baris = {
                "kunci": k,
                "skenario": skenario,
                "penanda": v.get("penanda"),
                "sumber": v.get("sumber"),
                "kalimat": v.get("kalimat"),
                "kalimat_utuh": v.get("kalimat_utuh") or v.get("kalimat"),
                "kemiripan_kosinus": v.get("kemiripan"),
                "kosinus_paling_mirip": v.get("paling_mirip"),
            }
            if not v.get("valid") or not v.get("sumber"):
                baris.update(putusan=TANPA_SUMBER, alasan="Nomor penanda tidak ada pada daftar sumber.", kutipan=[])
            elif seperti_nama_gerakan(v.get("kalimat", "")):
                if retriever is None:
                    from src.retriever import Retriever
                    print("Memuat BGE-M3 dan ChromaDB...")
                    retriever = Retriever()
                baris.update(nilai_nama_gerakan(retriever, v["sumber"], v["kalimat"]))
            else:
                if retriever is None:
                    from src.retriever import Retriever
                    print("Memuat BGE-M3 dan ChromaDB...")
                    retriever = Retriever()
                kutipan = kutipan_teratas(retriever, v["sumber"], normalkan(retriever.embed_texts([v["kalimat"]])[0]),
                                          v["kalimat"])
                baris["kutipan"] = [{"chunk_index": i, "teks": t} for i, t in kutipan]
                if not kutipan:
                    baris.update(putusan=TANPA_SUMBER, alasan="Dokumen tidak ditemukan pada ChromaDB.")
                else:
                    if llm is None:
                        from src.llm_penilai import buat_llm_penilai
                        llm = buat_llm_penilai(judge, temperature=0.0)
                    baris.update(nilai(llm, v["kalimat"], v["sumber"], kutipan, baris["kalimat_utuh"]))
                    time.sleep(JEDA_DETIK)
            penilaian.append(baris)
            print(f"[{nomor}/{len(daftar)}] {skenario} {baris['penanda']}: {baris['putusan']}")
            if nomor % 10 == 0:
                simpan(sidik, judge, gabung(penilaian, selesai), False)
    except KuotaHarianHabis:
        simpan(sidik, judge, gabung(penilaian, selesai), False)
        print("Kuota harian model habis. Jalankan perintah yang sama lagi setelah kuota pulih, "
              "penilaian dilanjutkan tanpa mengulang yang sudah dinilai.")
        return

    simpan(sidik, judge, penilaian, True)
    ringkasan = ringkas(penilaian)
    print(f"\nRingkasan: {json.dumps(ringkasan, ensure_ascii=False, indent=2)}")
    print(f"Tersimpan: {KELUARAN}")
    tulis_sampel_manual(penilaian)


if __name__ == "__main__":
    main()
