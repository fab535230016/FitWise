"""Uji verifikasi penanda sumber dengan vektor buatan, tanpa BGE-M3 dan tanpa ChromaDB."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pipeline import TrainingPlanPipeline
from src.retriever import RetrievedDocument
from src.verifikasi import kalimat_bertanda, ringkas_verifikasi, verifikasi_penanda


def dokumen(source):
    return RetrievedDocument(source=source, full_text="isi", best_distance=None,
                             num_chunks=2, num_hit_chunks=1, is_core=False, hit_chunks=[])


class RetrieverVektor:
    """Kata kunci pada teks menentukan arah vektornya."""

    ARAH = {"volume": [1.0, 0.0, 0.0], "lutut": [0.0, 1.0, 0.0], "istirahat": [0.0, 0.0, 1.0]}

    def __init__(self):
        self.chunks = {
            "acsm.pdf": [("Volume latihan 10 set per minggu.", [1.0, 0.1, 0.0]),
                         ("Istirahat dua menit antar set.", [0.0, 0.1, 1.0])],
            "lutut.pdf": [("Kurangi squat dalam bila lutut nyeri.", [0.1, 1.0, 0.0])],
        }
        self.diminta = []

    def chunk_vectors(self, source):
        self.diminta.append(source)
        return self.chunks[source]

    def embed_texts(self, texts):
        hasil = []
        for t in texts:
            arah = next((v for k, v in self.ARAH.items() if k in t.lower()), [0.3, 0.3, 0.3])
            hasil.append(arah)
        return hasil

    def retrieve_full_documents(self, query, **kwargs):
        return [dokumen("acsm.pdf"), dokumen("lutut.pdf")]


def test_kalimat_pendek_diabaikan_dan_penanda_dibuang():
    teks = "Halo [S1]. Lakukan volume 10 set per minggu untuk pemula [S1, S2]. Hari 3 istirahat."
    hasil = kalimat_bertanda(teks)
    assert hasil == [("Lakukan volume 10 set per minggu untuk pemula.", [1, 2])]


def test_chunk_paling_mirip_dipilih_dari_dokumen_yang_dirujuk():
    teks = "Lakukan volume 10 set per minggu untuk pemula [S1]."
    hasil = verifikasi_penanda(teks, [dokumen("acsm.pdf"), dokumen("lutut.pdf")], RetrieverVektor())
    assert len(hasil) == 1
    h = hasil[0]
    assert h["penanda"] == "S1" and h["sumber"] == "acsm.pdf" and h["chunk_index"] == 0
    assert h["cuplikan"].startswith("Volume latihan")
    assert h["pembanding"] == "S2" and h["paling_mirip"] is True
    assert h["kemiripan"] > h["kemiripan_pembanding"]


def test_dokumen_lain_lebih_mirip_ditandai():
    teks = "Kurangi squat dalam karena lutut kamu sering nyeri [S1]."
    h = verifikasi_penanda(teks, [dokumen("acsm.pdf"), dokumen("lutut.pdf")], RetrieverVektor())[0]
    assert h["paling_mirip"] is False and h["pembanding"] == "S2"


def test_penanda_di_luar_jangkauan_tidak_valid():
    teks = "Lakukan volume 10 set per minggu untuk pemula [S3]."
    h = verifikasi_penanda(teks, [dokumen("acsm.pdf"), dokumen("lutut.pdf")], RetrieverVektor())[0]
    assert h["valid"] is False and h["sumber"] is None


def test_ringkasan_menghitung_rata_dan_paling_mirip():
    hasil = [
        {"valid": True, "kemiripan": 0.8, "paling_mirip": True},
        {"valid": True, "kemiripan": 0.6, "paling_mirip": False},
        {"valid": False},
    ]
    r = ringkas_verifikasi(hasil)
    assert r == {"jumlah_penanda": 3, "jumlah_valid": 2, "rata_kemiripan": 0.7, "jumlah_paling_mirip": 1}


def test_pipeline_melampirkan_verifikasi_pada_rencana():
    jawaban = iter([{"tujuan_latihan": "hipertrofi", "frekuensi_tersedia": 3,
                     "level_pengalaman": "pemula", "riwayat_cedera": [], "usia": 21}])
    p = TrainingPlanPipeline(
        retriever=RetrieverVektor(),
        analyze_fn=lambda m, current_riwayat_cedera=None: next(jawaban),
        generate_fn=lambda profil, konteks: "Lakukan volume 10 set per minggu untuk pemula [S1].",
        compliance_fn=lambda rencana, batasan: {"patuh": True, "pelanggaran": []},
        media_fn=lambda teks: [],
    )
    p.run("pemula hipertrofi 3x seminggu tanpa cedera umur 21")
    hasil = p.run("ya")
    assert hasil.status == "rencana_siap"
    assert hasil.verifikasi and hasil.verifikasi[0]["sumber"] == "acsm.pdf"


def test_kegagalan_verifikasi_tidak_menggagalkan_rencana():
    def rusak(teks, documents, retriever):
        raise RuntimeError("model embedding tidak tersedia")

    jawaban = iter([{"tujuan_latihan": "hipertrofi", "frekuensi_tersedia": 3,
                     "level_pengalaman": "pemula", "riwayat_cedera": [], "usia": 21}])
    p = TrainingPlanPipeline(
        retriever=RetrieverVektor(),
        analyze_fn=lambda m, current_riwayat_cedera=None: next(jawaban),
        generate_fn=lambda profil, konteks: "Lakukan volume 10 set per minggu untuk pemula [S1].",
        compliance_fn=lambda rencana, batasan: {"patuh": True, "pelanggaran": []},
        media_fn=lambda teks: [],
        verify_fn=rusak,
    )
    p.run("pemula hipertrofi 3x seminggu tanpa cedera umur 21")
    hasil = p.run("ya")
    assert hasil.status == "rencana_siap" and hasil.plan
    assert hasil.verifikasi == []
    assert any("Verifikasi penanda" in w for w in hasil.warnings)
