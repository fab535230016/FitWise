"""Faithfulness dengan konteks terarah: klaim hasil pemecahan RAGAs dinilai ulang memakai potongan dokumen yang relevan.

Faithfulness RAGAs standar memberikan seluruh dokumen sekaligus kepada judge (ratusan ribu karakter), sehingga
fakta yang sebenarnya tertulis dapat terlewat. Script ini memakai klaim yang sama persis, lalu setiap klaim
dinilai terhadap potongan dokumen yang paling relevan dari dokumen konteks yang sama. Faithfulness standar
tetap dilaporkan di sampingnya.

Pemakaian:
    python -m evaluation.faithfulness_terarah
"""

from __future__ import annotations

import csv
import json
import math
import re
import statistics
import sys
import time
import types
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import config

FOLDER = Path(__file__).resolve().parent / "results"
MASUKAN = FOLDER / "ragas_eval_results.json"
KELUARAN = FOLDER / "faithfulness_terarah.json"
DAFTAR = FOLDER / "faithfulness_terarah_klaim.csv"
CHUNK_KOSINUS = 6
CHUNK_LEKSIKAL = 2
JEDA_DETIK = 5

PROMPT = """Kamu adalah penilai faithfulness. Untuk setiap butir pada DAFTAR KLAIM, nilai apakah klaim
dapat disimpulkan langsung dari salah satu kutipan yang disebut pada "kutipan_yang_boleh_dipakai".
Kutipan lengkapnya ada pada KUTIPAN.

Putusan 1 bila klaim dapat disimpulkan langsung dari kutipan. Putusan 0 bila tidak dapat disimpulkan
atau bertentangan. Nilai HANYA berdasarkan kutipan, jangan memakai pengetahuan umum. Kutipan berbahasa
Inggris dan klaim berbahasa Indonesia, sehingga yang dinilai adalah kesamaan maknanya.

DAFTAR KLAIM:
{daftar}

KUTIPAN:
{kutipan}

Balas HANYA JSON dengan format:
{{"hasil": [{{"no": 1, "putusan": 1 atau 0, "kutipan": "kode kutipan pendukung atau kosong", "alasan": "satu kalimat"}}]}}
Sertakan satu objek untuk setiap butir."""


class KuotaHarianHabis(Exception):
    """Kuota harian habis, dilanjutkan pada run berikutnya."""


def sah(v) -> bool:
    return isinstance(v, (int, float)) and not (isinstance(v, float) and math.isnan(v))


def rata(nilai: list) -> dict:
    bersih = [v for v in nilai if sah(v)]
    if not bersih:
        return {"n": 0, "rata": None, "sb": None, "median": None}
    return {"n": len(bersih), "rata": round(statistics.mean(bersih), 4),
            "sb": round(statistics.stdev(bersih), 4) if len(bersih) > 1 else 0.0,
            "median": round(statistics.median(bersih), 4)}


def teks_jawaban(konten) -> str:
    if isinstance(konten, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in konten)
    return str(konten or "")


def urai(jawaban: str) -> dict:
    m = re.search(r"\{.*\}", jawaban, re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def nilai_batch(llm, klaim: list[str], kandidat, pustaka) -> list[dict]:
    kode, blok = {}, []
    for daftar in kandidat:
        for n, i, _ in daftar:
            if (n, i) not in kode:
                kode[(n, i)] = f"K{len(kode) + 1}"
                blok.append(f"[{kode[(n, i)]} | Sumber {n}: {pustaka.documents[n - 1].source}]\n{pustaka.dokumen(n)[0][i]}")
    butir = [{"no": j + 1, "klaim": k, "kutipan_yang_boleh_dipakai": [kode[(n, i)] for n, i, _ in d]}
             for j, (k, d) in enumerate(zip(klaim, kandidat))]
    pesan = PROMPT.format(daftar=json.dumps(butir, ensure_ascii=False, indent=1), kutipan="\n\n".join(blok))
    for percobaan in range(config.RETRY_MAX_ATTEMPTS):
        try:
            isi = urai(teks_jawaban(llm.invoke(pesan).content))
            hasil = {}
            for item in isi.get("hasil", []) or []:
                try:
                    no, putusan = int(item.get("no")), int(item.get("putusan"))
                except (TypeError, ValueError):
                    continue
                if putusan in (0, 1):
                    hasil[no] = {"putusan": putusan, "alasan": str(item.get("alasan", "")),
                                 "kutipan": str(item.get("kutipan", ""))}
            if len(hasil) >= len(klaim):
                return [hasil[j + 1] for j in range(len(klaim))]
            print(f"    [warn] judge hanya menilai {len(hasil)} dari {len(klaim)} klaim, diulang")
        except Exception as e:
            if "perday" in str(e).lower().replace(" ", ""):
                raise KuotaHarianHabis(str(e)) from e
            print(f"    [warn] {type(e).__name__}: {str(e)[:120]}")
        time.sleep(min(config.RETRY_BASE_DELAY_SECONDS * 2 ** percobaan, config.RETRY_MAX_DELAY_SECONDS))
    return [{"putusan": None, "alasan": "gagal dinilai", "kutipan": ""} for _ in klaim]


def simpan(data: dict, per_skenario: list[dict], tuntas: bool) -> None:
    from evaluation.faithfulness_per_jenis import kategori
    ringkasan = {}
    for lengan in config.EVAL_ARMS:
        bagian = [p for p in per_skenario if p["lengan"] == lengan]
        ringkasan[lengan] = {
            "faithfulness_ragas_standar": rata([p["faithfulness_standar"] for p in bagian]),
            "faithfulness_terarah": rata([p["faithfulness_terarah"] for p in bagian]),
            "faithfulness_terarah_tanpa_penataan": rata([p["faithfulness_terarah_tanpa_penataan"] for p in bagian]),
        }
    KELUARAN.write_text(json.dumps({
        "dijalankan_pada": datetime.now().isoformat(timespec="seconds"),
        "dijalankan_untuk": data.get("dijalankan_pada"),
        "sidik_kode": data.get("konfigurasi", {}).get("sidik_kode", {}).get("sha256"),
        "model_penilai": config.EVAL_JUDGE_MODEL or config.GEMINI_MODEL,
        "chunk_kosinus": CHUNK_KOSINUS,
        "chunk_leksikal": CHUNK_LEKSIKAL,
        "tuntas": tuntas,
        "ringkasan": ringkasan,
        "per_skenario": per_skenario,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(DAFTAR, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["skenario", "lengan", "kategori", "klaim", "putusan_ragas_standar", "putusan_terarah",
                     "alasan_terarah", "putusan_manual", "catatan"])
        for p in per_skenario:
            for k in p["klaim"]:
                w.writerow([p["skenario"], p["lengan"], k["kategori"], k["klaim"], k["putusan_standar"],
                            k["putusan_terarah"], k["alasan_terarah"], "", ""])


def main() -> None:
    from evaluation.faithfulness_per_jenis import kategori
    from src.llm_penilai import buat_llm_penilai
    from src.retriever import Retriever
    from src.verifikasi_sitasi import PustakaChunk, _normalkan

    if not MASUKAN.exists():
        print(f"{MASUKAN.name} belum ada. Jalankan evaluation.run_eval terlebih dahulu.")
        return
    data = json.loads(MASUKAN.read_text(encoding="utf-8"))
    lama = {}
    if KELUARAN.exists():
        try:
            isi = json.loads(KELUARAN.read_text(encoding="utf-8"))
            if isi.get("dijalankan_untuk") == data.get("dijalankan_pada"):
                lama = {(p["skenario"], p["lengan"]): p for p in isi.get("per_skenario", []) if p.get("tuntas")}
        except ValueError:
            lama = {}

    llm = buat_llm_penilai(config.EVAL_JUDGE_MODEL or config.GEMINI_MODEL, temperature=0.0)
    retriever = Retriever()
    per_skenario: list[dict] = []
    habis = False
    for h in data.get("hasil", []):
        dokumen = [types.SimpleNamespace(source=s) for s in h.get("retrieved_sources", [])]
        pustaka = PustakaChunk(retriever, dokumen)
        frekuensi = (h.get("extracted_profile") or {}).get("frekuensi_tersedia")
        for lengan, a in h.get("arms", {}).items():
            klaim = [k["klaim"] for k in (a.get("bukti_judge") or {}).get("klaim") or []]
            if not klaim or not dokumen:
                continue
            if (h["scenario_id"], lengan) in lama:
                per_skenario.append(lama[(h["scenario_id"], lengan)])
                continue
            catatan = {"skenario": h["scenario_id"], "lengan": lengan, "tuntas": False,
                       "faithfulness_standar": a.get("faithfulness"),
                       "faithfulness_terarah": None, "faithfulness_terarah_tanpa_penataan": None, "klaim": []}
            if not habis:
                print(f"[{h['scenario_id']}/{lengan}] menilai {len(klaim)} klaim dengan konteks terarah")
                vektor = [_normalkan(v) for v in retriever.embed_texts(klaim)]
                semua = list(range(1, len(dokumen) + 1))
                kandidat = [pustaka.kandidat(v, k, semua, CHUNK_KOSINUS, CHUNK_LEKSIKAL) for k, v in zip(klaim, vektor)]
                try:
                    hasil = []
                    for awal in range(0, len(klaim), config.SITASI_UKURAN_BATCH):
                        hasil += nilai_batch(llm, klaim[awal:awal + config.SITASI_UKURAN_BATCH],
                                             kandidat[awal:awal + config.SITASI_UKURAN_BATCH], pustaka)
                        time.sleep(JEDA_DETIK)
                except KuotaHarianHabis:
                    habis = True
                    hasil = None
                if hasil is not None:
                    asli = (a.get("bukti_judge") or {}).get("klaim") or []
                    for k, ka, v in zip(klaim, asli, hasil):
                        catatan["klaim"].append({"klaim": k, "kategori": kategori(k, frekuensi),
                                                 "putusan_standar": ka.get("putusan"),
                                                 "putusan_terarah": v["putusan"], "alasan_terarah": v["alasan"]})
                    nilai = [k["putusan_terarah"] for k in catatan["klaim"]]
                    if all(x is not None for x in nilai):
                        catatan["tuntas"] = True
                        catatan["faithfulness_terarah"] = round(sum(nilai) / len(nilai), 4)
                        tanpa = [k["putusan_terarah"] for k in catatan["klaim"] if k["kategori"] != "murni_penataan"]
                        if tanpa:
                            catatan["faithfulness_terarah_tanpa_penataan"] = round(sum(tanpa) / len(tanpa), 4)
                    print(f"    standar={a.get('faithfulness')}  terarah={catatan['faithfulness_terarah']}")
            per_skenario.append(catatan)
            simpan(data, per_skenario, False)
    tuntas = all(p["tuntas"] for p in per_skenario) and not habis
    simpan(data, per_skenario, tuntas)
    print(json.dumps(json.loads(KELUARAN.read_text(encoding="utf-8"))["ringkasan"], ensure_ascii=False, indent=2))
    print(f"Tersimpan: {KELUARAN}\nDaftar klaim: {DAFTAR}")
    if habis:
        print("Kuota harian habis. Jalankan perintah yang sama lagi setelah kuota pulih, yang sudah tuntas tidak diulang.")


if __name__ == "__main__":
    main()
