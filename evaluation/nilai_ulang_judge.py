"""Nilai ulang rencana yang sudah tersimpan memakai model penilai (judge) lain, tanpa menyusun rencana ulang.

Dipakai untuk membandingkan sensitivitas skor RAGAs terhadap judge, misalnya rencana run final
yang dinilai Gemini 3.6 Flash dinilai ulang dengan Gemini 3.1 Flash Lite, atau rencana run lama
dinilai ulang dengan judge run final agar perbandingannya setara.

Pemakaian:
    python -m evaluation.nilai_ulang_judge --judge gemini-3.1-flash-lite
    python -m evaluation.nilai_ulang_judge --judge gemini-3.6-flash --masukan evaluation/results/arsip_xxx/ragas_eval_results.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import types
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import config

FOLDER = Path(__file__).resolve().parent / "results"


def nama_berkas(model: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in model)


def rata(nilai: list) -> dict:
    from evaluation.run_eval import is_valid_score
    bersih = [v for v in nilai if is_valid_score(v)]
    if not bersih:
        return {"n": 0, "rata": None, "sb": None}
    return {"n": len(bersih), "rata": round(statistics.mean(bersih), 4),
            "sb": round(statistics.stdev(bersih), 4) if len(bersih) > 1 else 0.0}


def simpan(keluaran: Path, sumber: dict, masukan: Path, judge: str, hasil: list[dict], tuntas: bool) -> None:
    from evaluation.run_eval import is_valid_score
    lengan = sorted({a for h in hasil for a in h["arms"]})
    ringkasan, selisih = {}, {}
    for a in lengan:
        lama_f = [h["arms"][a].get("faithfulness_judge_asli") for h in hasil if a in h["arms"]]
        baru_f = [h["arms"][a].get("faithfulness") for h in hasil if a in h["arms"]]
        lama_g = [h["arms"][a].get("groundedness_judge_asli") for h in hasil if a in h["arms"]]
        baru_g = [h["arms"][a].get("groundedness") for h in hasil if a in h["arms"]]
        ringkasan[a] = {
            "faithfulness_judge_asli": rata(lama_f), "faithfulness_judge_ulang": rata(baru_f),
            "groundedness_judge_asli": rata(lama_g), "groundedness_judge_ulang": rata(baru_g),
        }
        pasangan = [(b - l) for l, b in zip(lama_f, baru_f) if is_valid_score(l) and is_valid_score(b)]
        selisih[a] = {
            "n_berpasangan": len(pasangan),
            "rata_selisih_faithfulness": round(statistics.mean(pasangan), 4) if pasangan else None,
            "judge_ulang_lebih_tinggi": sum(1 for d in pasangan if d > 0),
            "sama": sum(1 for d in pasangan if d == 0),
            "judge_ulang_lebih_rendah": sum(1 for d in pasangan if d < 0),
        }
    keluaran.write_text(json.dumps({
        "dijalankan_pada": datetime.now().isoformat(timespec="seconds"),
        "masukan": str(masukan),
        "masukan_dijalankan_pada": sumber.get("dijalankan_pada"),
        "model_penyusun_masukan": sumber.get("konfigurasi", {}).get("model", config.GEMINI_MODEL),
        "model_judge_asli": sumber.get("konfigurasi", {}).get("model_penilai"),
        "model_judge_ulang": judge,
        "tuntas": tuntas,
        "ringkasan": ringkasan,
        "selisih_judge_ulang_minus_asli": selisih,
        "hasil": hasil,
    }, ensure_ascii=False, indent=2), encoding="utf-8")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--judge", required=True, help="model penilai yang dipakai untuk menilai ulang")
    parser.add_argument("--masukan", default=str(FOLDER / "ragas_eval_results.json"))
    parser.add_argument("--keluaran", default=None)
    parser.add_argument("--lengan", nargs="*", default=None, help="lengan yang dinilai ulang, bawaan semua")
    args = parser.parse_args()

    from evaluation.run_eval import (
        KuotaHarianHabis, ScenarioResult, build_evaluator_llm, is_valid_score,
        konteks_tersimpan, pertanyaan_penilai, rasio_klaim, score_one,
    )
    from src.citations import strip_source_markers
    from src.retriever import Retriever

    masukan = Path(args.masukan)
    if not masukan.exists():
        print(f"{masukan} tidak ditemukan.")
        return
    keluaran = Path(args.keluaran) if args.keluaran else masukan.parent / f"nilai_ulang_judge_{nama_berkas(args.judge)}.json"
    sumber = json.loads(masukan.read_text(encoding="utf-8"))

    lama = {}
    if keluaran.exists():
        try:
            isi = json.loads(keluaran.read_text(encoding="utf-8"))
            if isi.get("masukan_dijalankan_pada") == sumber.get("dijalankan_pada") and isi.get("model_judge_ulang") == args.judge:
                lama = {h["scenario_id"]: h for h in isi.get("hasil", [])}
        except ValueError:
            lama = {}

    config.EVAL_JUDGE_MODEL = args.judge
    evaluator_llm = build_evaluator_llm()
    pipeline = types.SimpleNamespace(retriever=Retriever())
    hasil: list[dict] = []
    tuntas = True

    for h in sumber.get("hasil", []):
        r = ScenarioResult(**h)
        catatan = lama.get(r.scenario_id, {"scenario_id": r.scenario_id, "arms": {}})
        lengan = args.lengan or list(r.arms)
        konteks = None
        for a in lengan:
            if a not in r.arms:
                continue
            sudah = catatan["arms"].get(a, {})
            if is_valid_score(sudah.get("faithfulness")) and is_valid_score(sudah.get("groundedness")):
                continue
            if konteks is None:
                konteks = konteks_tersimpan(pipeline, r)
                if konteks is None:
                    print(f"[{r.scenario_id}] konteks tidak bisa disusun ulang persis, dilewati")
                    tuntas = False
                    break
            print(f"[{r.scenario_id}] {a}: menilai ulang dengan {args.judge}")
            try:
                faith, ground, bukti = await score_one(
                    evaluator_llm, pertanyaan_penilai(r.extracted_profile),
                    strip_source_markers(r.arms[a]["plan"]), konteks,
                )
            except KuotaHarianHabis:
                hasil.append(catatan)
                sisa = [x for x in lama.values() if x["scenario_id"] not in {y["scenario_id"] for y in hasil}]
                simpan(keluaran, sumber, masukan, args.judge, hasil + sisa, False)
                print("Kuota harian habis. Jalankan perintah yang sama lagi setelah kuota pulih, "
                      "yang sudah dinilai tidak diulang.")
                return
            catatan["arms"][a] = {
                "faithfulness": faith,
                "groundedness": ground,
                "claims": rasio_klaim(bukti, faith),
                "faithfulness_judge_asli": r.arms[a].get("faithfulness"),
                "groundedness_judge_asli": r.arms[a].get("groundedness"),
                "bukti_judge": bukti,
            }
            print(f"    faithfulness {r.arms[a].get('faithfulness')} -> {faith}   groundedness {r.arms[a].get('groundedness')} -> {ground}")
            if not (is_valid_score(faith) and is_valid_score(ground)):
                tuntas = False
            await asyncio.sleep(config.API_PACING_DELAY_SECONDS)
        hasil.append(catatan)
        sudah_ada = {y["scenario_id"] for y in hasil}
        simpan(keluaran, sumber, masukan, args.judge,
               hasil + [x for x in lama.values() if x["scenario_id"] not in sudah_ada], False)

    simpan(keluaran, sumber, masukan, args.judge, hasil, tuntas)
    isi = json.loads(keluaran.read_text(encoding="utf-8"))
    print(json.dumps({"ringkasan": isi["ringkasan"], "selisih": isi["selisih_judge_ulang_minus_asli"]},
                     ensure_ascii=False, indent=2))
    print(f"Tersimpan: {keluaran}")
    if not tuntas:
        print("Ada skor yang kosong atau dilewati. Jalankan perintah yang sama lagi untuk mencoba ulang.")


if __name__ == "__main__":
    asyncio.run(main())
