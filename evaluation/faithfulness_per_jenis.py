"""Faithfulness per jenis klaim: isi rekomendasi, campuran, dan murni penataan jadwal.

Klaim murni penataan (pembagian hari, hari istirahat, frekuensi yang sama dengan profil
pengguna) dikeluarkan dari perhitungan karena aturan 11 pada prompt menyatakannya sebagai
penataan praktis, bukan kutipan. Klaim campuran dibuang label harinya lalu dinilai ulang
oleh judge yang sama terhadap konteks yang sama, sehingga isi gerakan dan angkanya tetap diperiksa.

Pemakaian:
    python -m evaluation.faithfulness_per_jenis
"""

from __future__ import annotations

import asyncio
import csv
import json
import math
import re
import statistics
import sys
import types
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import config

FOLDER = Path(__file__).resolve().parent / "results"
MASUKAN = FOLDER / "ragas_eval_results.json"
KELUARAN = FOLDER / "faithfulness_per_jenis.json"
DAFTAR_KLAIM = FOLDER / "faithfulness_per_jenis_klaim.csv"

ANGKA_KATA = {"satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6, "tujuh": 7}
URUTAN_KATA = r"pertama|kedua|ketiga|keempat|kelima|keenam|ketujuh"

POLA_HARI = re.compile(rf"\bhari\s*(?:ke-?\s*)?(?:\d+|{URUTAN_KATA})\b", re.I)
POLA_FREKUENSI = re.compile(
    r"\b(\d+|satu|dua|tiga|empat|lima|enam|tujuh)\s*(?:hari|sesi|kali)\s*"
    r"(?:latihan\s*)?(?:dalam\s+|per\s+|tiap\s+|setiap\s+)?(?:seminggu|minggu)\b",
    re.I,
)
POLA_ISI = re.compile(
    r"\bset\b|repetisi|\brep\b|detik|menit|persen|%|1\s*rm|\brir\b|terdiri dari|kelompok otot|"
    r"intensitas|volume|beban|kegagalan|\bgagal\b|gerakan|"
    r"\b\w+\s+(?:press|squat|squats|curl|curls|row|rows|pulldown|pulldowns|pull-downs?|raise|raises|"
    r"extension|extensions|deadlift|lunge|lunges|fly|flyes|plank|bridge|pushdown|dip|dips)\b",
    re.I,
)
POLA_HAPUS_TENGAH = re.compile(
    rf"\s*,?\s*\b(?:pada|di|untuk|selama)\s+hari\s*(?:ke-?\s*)?(?:\d+|{URUTAN_KATA})"
    rf"(?:\s*(?:,|dan)\s*(?:hari\s*)?(?:\d+|{URUTAN_KATA}))*",
    re.I,
)
POLA_HAPUS_AWAL = re.compile(
    rf"^\s*hari\s*(?:ke-?\s*)?(?:\d+|{URUTAN_KATA})(?:\s*(?:,|dan)\s*(?:hari\s*)?(?:\d+|{URUTAN_KATA}))*"
    r"\s*(?:difokuskan pada|berfokus pada|fokus pada|digunakan untuk|dipakai untuk|untuk|adalah|berisi|:|,)?\s*",
    re.I,
)


def nama_gerakan_katalog() -> list[str]:
    try:
        katalog = json.loads(Path(config.EXERCISE_CATALOG_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    nama = set()
    for g in katalog.get("gerakan", []):
        for n in [g.get("nama"), g.get("nama_id"), *(g.get("alias") or [])]:
            if n and len(n) >= 4:
                nama.add(n.lower())
    return sorted(nama, key=len, reverse=True)


GERAKAN = nama_gerakan_katalog()


def angka_frekuensi(m: re.Match) -> int | None:
    nilai = m.group(1).lower()
    return int(nilai) if nilai.isdigit() else ANGKA_KATA.get(nilai)


def ada_isi(klaim: str, frekuensi: int | None = None) -> bool:
    teks = klaim.lower()
    if POLA_ISI.search(klaim) or any(n in teks for n in GERAKAN):
        return True
    return any(angka_frekuensi(m) != frekuensi for m in POLA_FREKUENSI.finditer(klaim))


def frekuensi_profil(klaim: str, frekuensi: int | None) -> bool:
    if not frekuensi:
        return False
    return any(angka_frekuensi(m) == frekuensi for m in POLA_FREKUENSI.finditer(klaim))


def kategori(klaim: str, frekuensi: int | None) -> str:
    penataan = bool(POLA_HARI.search(klaim)) or frekuensi_profil(klaim, frekuensi)
    if not penataan:
        return "isi"
    return "campuran" if ada_isi(klaim, frekuensi) else "murni_penataan"


def lucuti_hari(klaim: str, frekuensi: int | None = None) -> str:
    teks = klaim
    if frekuensi:
        for m in list(POLA_FREKUENSI.finditer(teks)):
            if angka_frekuensi(m) == frekuensi:
                teks = re.sub(
                    rf"\s*,?\s*(?:dengan|pada|selama|sebanyak|yaitu)?\s*(?:frekuensi\s+)?{re.escape(m.group(0))}",
                    "", teks, count=1, flags=re.I,
                )
    teks = POLA_HAPUS_TENGAH.sub("", teks)
    teks = POLA_HAPUS_AWAL.sub("", teks)
    teks = re.sub(r"\s{2,}", " ", POLA_HARI.sub("", teks)).strip(" ,")
    return teks[:1].upper() + teks[1:] if teks else teks


def rata(nilai: list[float]) -> dict:
    nilai = [v for v in nilai if v is not None and not math.isnan(v)]
    if not nilai:
        return {"n": 0, "rata": None, "sb": None, "median": None}
    return {
        "n": len(nilai),
        "rata": round(statistics.mean(nilai), 4),
        "sb": round(statistics.stdev(nilai), 4) if len(nilai) > 1 else 0.0,
        "median": round(statistics.median(nilai), 4),
    }


async def nilai_ulang(evaluator_llm, klaim: list[str], konteks: list[str]) -> list[dict]:
    from ragas.metrics import Faithfulness
    from evaluation.run_eval import cek_kuota_harian

    metrik = Faithfulness(llm=evaluator_llm)
    for percobaan in range(config.RETRY_MAX_ATTEMPTS):
        try:
            hasil = await metrik._create_verdicts({"retrieved_contexts": konteks}, klaim, None)
            putusan = hasil.statements
            if len(putusan) == len(klaim):
                return [{"putusan": int(v.verdict), "alasan": v.reason} for v in putusan]
            print(f"    [warn] judge mengembalikan {len(putusan)} putusan untuk {len(klaim)} klaim, diulang")
        except Exception as e:
            cek_kuota_harian(e)
            print(f"    [warn] {type(e).__name__}: {str(e)[:120]}")
        await asyncio.sleep(min(config.RETRY_BASE_DELAY_SECONDS * 2 ** percobaan, config.RETRY_MAX_DELAY_SECONDS))
    return [{"putusan": None, "alasan": "gagal dinilai"} for _ in klaim]


async def main() -> None:
    from evaluation.run_eval import KuotaHarianHabis, ScenarioResult, build_evaluator_llm, konteks_tersimpan
    from src.retriever import Retriever

    if not MASUKAN.exists():
        print(f"{MASUKAN.name} belum ada. Jalankan evaluation.run_eval terlebih dahulu.")
        return
    data = json.loads(MASUKAN.read_text(encoding="utf-8"))
    sidik = data.get("konfigurasi", {}).get("sidik_kode", {}).get("sha256")
    lama = {}
    if KELUARAN.exists():
        try:
            isi_lama = json.loads(KELUARAN.read_text(encoding="utf-8"))
            if isi_lama.get("sidik_kode") == sidik and isi_lama.get("dijalankan_untuk") == data.get("dijalankan_pada"):
                lama = {(b["skenario"], b["lengan"]): b for b in isi_lama.get("per_skenario", [])
                        if b.get("tuntas")}
        except ValueError:
            lama = {}

    evaluator_llm = build_evaluator_llm()
    pipeline = types.SimpleNamespace(retriever=Retriever())
    per_skenario: list[dict] = []
    baris_klaim: list[dict] = []
    habis = False

    for h in data.get("hasil", []):
        r = ScenarioResult(**h)
        frekuensi = (r.extracted_profile or {}).get("frekuensi_tersedia")
        for lengan, a in r.arms.items():
            klaim = (a.get("bukti_judge") or {}).get("klaim") or []
            if not klaim:
                continue
            if (r.scenario_id, lengan) in lama:
                catatan = lama[(r.scenario_id, lengan)]
                per_skenario.append(catatan)
                baris_klaim.extend(catatan["klaim"])
                continue
            daftar = []
            for k in klaim:
                jenis = kategori(k["klaim"], frekuensi)
                daftar.append({
                    "skenario": r.scenario_id, "lengan": lengan, "kategori": jenis,
                    "klaim": k["klaim"], "putusan_asli": k["putusan"], "alasan_asli": k.get("alasan", ""),
                    "klaim_dinilai_ulang": lucuti_hari(k["klaim"], frekuensi) if jenis == "campuran" else "",
                    "putusan_ulang": None, "alasan_ulang": "",
                })
            campuran = [d for d in daftar if d["kategori"] == "campuran"]
            tuntas = True
            if campuran and not habis:
                konteks = konteks_tersimpan(pipeline, r)
                if konteks is None:
                    print(f"[{r.scenario_id}/{lengan}] konteks tidak bisa disusun ulang persis, klaim campuran tidak dinilai ulang")
                    tuntas = False
                else:
                    print(f"[{r.scenario_id}/{lengan}] menilai ulang {len(campuran)} klaim campuran")
                    try:
                        hasil = await nilai_ulang(evaluator_llm, [d["klaim_dinilai_ulang"] for d in campuran], konteks)
                    except KuotaHarianHabis:
                        habis = True
                        hasil = None
                    if hasil is None:
                        tuntas = False
                    else:
                        for d, v in zip(campuran, hasil):
                            d["putusan_ulang"] = v["putusan"]
                            d["alasan_ulang"] = v["alasan"]
                        tuntas = all(v["putusan"] is not None for v in hasil)
                    await asyncio.sleep(config.API_PACING_DELAY_SECONDS)
            elif campuran:
                tuntas = False

            isi = [d for d in daftar if d["kategori"] == "isi"]
            murni = [d for d in daftar if d["kategori"] == "murni_penataan"]
            dihitung = [d["putusan_asli"] for d in isi] + [d["putusan_ulang"] for d in campuran]
            rekomendasi = (sum(dihitung) / len(dihitung)) if dihitung and None not in dihitung else None
            per_skenario.append({
                "skenario": r.scenario_id, "lengan": lengan, "tuntas": tuntas,
                "faithfulness_keseluruhan": a.get("faithfulness"),
                "faithfulness_rekomendasi": round(rekomendasi, 4) if rekomendasi is not None else None,
                "jumlah": {"isi": len(isi), "campuran": len(campuran), "murni_penataan": len(murni)},
                "didukung": {
                    "isi": sum(d["putusan_asli"] for d in isi),
                    "campuran_sebelum_dilucuti": sum(d["putusan_asli"] for d in campuran),
                    "campuran_setelah_dilucuti": (sum(d["putusan_ulang"] for d in campuran)
                                                  if all(d["putusan_ulang"] is not None for d in campuran) else None),
                    "murni_penataan": sum(d["putusan_asli"] for d in murni),
                },
                "klaim": daftar,
            })
            baris_klaim.extend(daftar)

    ringkasan = {}
    for lengan in config.EVAL_ARMS:
        bagian = [p for p in per_skenario if p["lengan"] == lengan]
        total = {k: sum(p["jumlah"][k] for p in bagian) for k in ("isi", "campuran", "murni_penataan")}
        ringkasan[lengan] = {
            "faithfulness_keseluruhan": rata([p["faithfulness_keseluruhan"] for p in bagian]),
            "faithfulness_rekomendasi": rata([p["faithfulness_rekomendasi"] for p in bagian]),
            "jumlah_klaim": total,
        }

    semua_tuntas = all(p["tuntas"] for p in per_skenario) and not habis
    KELUARAN.write_text(json.dumps({
        "dijalankan_pada": datetime.now().isoformat(timespec="seconds"),
        "dijalankan_untuk": data.get("dijalankan_pada"),
        "sidik_kode": sidik,
        "model_penilai": config.EVAL_JUDGE_MODEL or config.GEMINI_MODEL,
        "tuntas": semua_tuntas,
        "aturan_kategori": {
            "murni_penataan": "menyebut hari tertentu atau frekuensi yang sama dengan profil, tanpa gerakan, set, repetisi, istirahat, atau intensitas",
            "campuran": "menyebut hari tertentu atau frekuensi profil sekaligus memuat gerakan, set, repetisi, istirahat, atau intensitas",
            "isi": "klaim lain",
            "faithfulness_rekomendasi": "(isi didukung + campuran didukung setelah label hari dibuang) / (isi + campuran)",
        },
        "ringkasan": ringkasan,
        "per_skenario": per_skenario,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    with open(DAFTAR_KLAIM, "w", encoding="utf-8-sig", newline="") as f:
        kolom = ["skenario", "lengan", "kategori", "klaim", "putusan_asli", "klaim_dinilai_ulang",
                 "putusan_ulang", "alasan_asli", "alasan_ulang", "kategori_manual", "catatan"]
        w = csv.DictWriter(f, fieldnames=kolom, extrasaction="ignore")
        w.writeheader()
        for b in baris_klaim:
            w.writerow({**b, "kategori_manual": "", "catatan": ""})

    print(json.dumps(ringkasan, ensure_ascii=False, indent=2))
    print(f"Tersimpan: {KELUARAN}")
    print(f"Daftar klaim untuk dicek manual: {DAFTAR_KLAIM}")
    if habis:
        print("Kuota harian model habis. Jalankan perintah yang sama lagi setelah kuota pulih, "
              "skenario yang sudah tuntas tidak dinilai ulang.")


if __name__ == "__main__":
    asyncio.run(main())
