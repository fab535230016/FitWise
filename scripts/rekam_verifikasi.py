"""Rekam hasil verifikasi penanda sumber untuk rencana pada evaluation/results/jejak_lampiran.json.

Pemakaian:
    python -m scripts.rekam_verifikasi
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.retriever import Retriever, RetrievedDocument
from src.verifikasi import verifikasi_penanda, ringkas_verifikasi

FOLDER = Path(__file__).resolve().parent.parent / "evaluation" / "results"


def main() -> None:
    jejak = json.loads((FOLDER / "jejak_lampiran.json").read_text(encoding="utf-8"))
    rencana = jejak["log_gemini"]["generate"][0]["rencana"]
    dokumen = [
        RetrievedDocument(source=d["source"], full_text="", best_distance=d["jarak_terkecil"],
                          num_chunks=d["jumlah_potongan"], num_hit_chunks=d["potongan_masuk_10_teratas"],
                          is_core=d["inti"])
        for d in jejak["dokumen_terpilih"]
    ]
    print("Memuat BGE-M3 dan ChromaDB...")
    hasil = verifikasi_penanda(rencana, dokumen, Retriever())
    ringkasan = ringkas_verifikasi(hasil)
    keluaran = FOLDER / "jejak_verifikasi.json"
    keluaran.write_text(json.dumps({
        "dijalankan_pada": datetime.now().isoformat(timespec="seconds"),
        "sumber": [d.source for d in dokumen],
        "ringkasan": ringkasan,
        "verifikasi": hasil,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Ringkasan: {ringkasan}")
    print(f"Tersimpan: {keluaran}")


if __name__ == "__main__":
    main()
