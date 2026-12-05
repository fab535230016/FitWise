"""Analisis statistik hasil evaluasi RAGAs: rata-rata, uji Wilcoxon berpasangan, koreksi Holm, rank-biserial, dan bootstrap.

Pemakaian:
    python -m evaluation.analisis_statistik
    python -m evaluation.analisis_statistik --hasil evaluation/results/arsip_otomatis_20260927_183358/ragas_eval_results.json
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path

import numpy as np
from scipy.stats import rankdata, wilcoxon

HASIL_BAWAAN = Path(__file__).resolve().parent / "results" / "ragas_eval_results.json"
METRIK = ("faithfulness", "groundedness")
PASANGAN = (("rag", "baseline"), ("rag", "context_only"), ("context_only", "baseline"))
JUMLAH_BOOTSTRAP = 10_000
SEED_BOOTSTRAP = 42


def sah(nilai) -> bool:
    return nilai is not None and not (isinstance(nilai, float) and math.isnan(nilai))


def muat_skor(path: Path) -> tuple[list[str], dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    skenario = [h["scenario_id"] for h in data["hasil"]]
    skor = {}
    for metrik in METRIK:
        for h in data["hasil"]:
            for arm, a in h["arms"].items():
                skor.setdefault((arm, metrik), []).append(a.get(metrik))
    return skenario, skor


def deskriptif(nilai: list) -> dict:
    bersih = [v for v in nilai if sah(v)]
    return {
        "n": len(bersih),
        "rata": round(statistics.mean(bersih), 4),
        "sb": round(statistics.stdev(bersih), 4) if len(bersih) > 1 else 0.0,
        "median": round(statistics.median(bersih), 4),
    }


def rank_biserial(selisih: np.ndarray) -> float:
    bukan_nol = selisih[selisih != 0]
    if bukan_nol.size == 0:
        return 0.0
    peringkat = rankdata(np.abs(bukan_nol))
    positif = peringkat[bukan_nol > 0].sum()
    negatif = peringkat[bukan_nol < 0].sum()
    return float((positif - negatif) / (positif + negatif))


def bootstrap_ci(selisih: np.ndarray, rng: np.random.Generator) -> tuple[float, float]:
    sampel = rng.choice(selisih, size=(JUMLAH_BOOTSTRAP, selisih.size), replace=True).mean(axis=1)
    return float(np.percentile(sampel, 2.5)), float(np.percentile(sampel, 97.5))


def holm(p_mentah: list[float]) -> list[float]:
    m = len(p_mentah)
    urutan = sorted(range(m), key=lambda i: p_mentah[i])
    hasil = [0.0] * m
    tertinggi = 0.0
    for posisi, i in enumerate(urutan):
        tertinggi = max(tertinggi, min(1.0, (m - posisi) * p_mentah[i]))
        hasil[i] = tertinggi
    return hasil


def uji_berpasangan(skor: dict) -> list[dict]:
    rng = np.random.default_rng(SEED_BOOTSTRAP)
    baris = []
    for metrik in METRIK:
        for a, b in PASANGAN:
            pasangan = [(x, y) for x, y in zip(skor[(a, metrik)], skor[(b, metrik)]) if sah(x) and sah(y)]
            selisih = np.array([x - y for x, y in pasangan])
            uji = wilcoxon(selisih, alternative="two-sided")
            bawah, atas = bootstrap_ci(selisih, rng)
            baris.append({
                "metrik": metrik,
                "pasangan": f"{a} vs {b}",
                "n": len(pasangan),
                "unggul": int((selisih > 0).sum()),
                "seri": int((selisih == 0).sum()),
                "kalah": int((selisih < 0).sum()),
                "rata_selisih": round(float(selisih.mean()), 4),
                "p": float(uji.pvalue),
                "r_rank_biserial": round(rank_biserial(selisih), 3),
                "ci95": [round(bawah, 4), round(atas, 4)],
            })
    for b, p in zip(baris, holm([b["p"] for b in baris])):
        b["p"] = round(b["p"], 4)
        b["p_holm"] = round(p, 4)
    return baris


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hasil", type=Path, default=HASIL_BAWAAN)
    args = parser.parse_args()

    skenario, skor = muat_skor(args.hasil)
    arms = sorted({arm for arm, _ in skor}, key=lambda x: ("rag", "context_only", "baseline").index(x)
                  if x in ("rag", "context_only", "baseline") else 9)
    ringkasan = {f"{arm}/{metrik}": deskriptif(skor[(arm, metrik)]) for arm in arms for metrik in METRIK}
    uji = uji_berpasangan(skor)

    print(f"Sumber: {args.hasil}  ({len(skenario)} skenario)\n")
    print(f"{'arm/metrik':<26}{'n':>3}{'rata':>9}{'sb':>9}{'median':>9}")
    for k, v in ringkasan.items():
        print(f"{k:<26}{v['n']:>3}{v['rata']:>9.4f}{v['sb']:>9.4f}{v['median']:>9.4f}")
    print(f"\n{'metrik':<14}{'pasangan':<26}{'U/S/K':>8}{'selisih':>9}{'p':>8}{'p Holm':>8}{'r':>7}  CI95")
    for b in uji:
        usk = f"{b['unggul']}/{b['seri']}/{b['kalah']}"
        print(f"{b['metrik']:<14}{b['pasangan']:<26}{usk:>8}{b['rata_selisih']:>9.4f}"
              f"{b['p']:>8.3f}{b['p_holm']:>8.3f}{b['r_rank_biserial']:>7.3f}  {b['ci95']}")

    keluaran = args.hasil.with_name("analisis_statistik.json")
    keluaran.write_text(json.dumps({"sumber": str(args.hasil), "skenario": skenario,
                                    "ringkasan": ringkasan, "uji_berpasangan": uji},
                                   ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nTersimpan: {keluaran}")


if __name__ == "__main__":
    main()
