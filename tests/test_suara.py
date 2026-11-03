"""Uji pembacaan jadwal dengan suara secara luring, tanpa memanggil Gemini."""

from __future__ import annotations
import io
import sys
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from src.config import config
from web import app as web_app
from web import suara


def respons_audio(data: bytes, mime: str = "audio/L16;codec=pcm;rate=24000"):
    bagian = SimpleNamespace(inline_data=SimpleNamespace(data=data, mime_type=mime))
    kandidat = SimpleNamespace(content=SimpleNamespace(parts=[bagian]))
    return SimpleNamespace(candidates=[kandidat])


class KlienTiruan:
    def __init__(self, hasil):
        self.hasil = list(hasil)
        self.panggilan = []
        self.models = self

    def generate_content(self, model, contents, config):
        self.panggilan.append((model, contents))
        aksi = self.hasil.pop(0)
        if isinstance(aksi, Exception):
            raise aksi
        return aksi


@pytest.fixture
def klien(monkeypatch):
    def pasang(*hasil):
        tiruan = KlienTiruan(hasil)
        monkeypatch.setattr(suara, "_klien_genai", lambda: tiruan)
        monkeypatch.setattr(config, "GEMINI_API_KEY", "kunci-uji")
        return tiruan

    suara.kosongkan_simpanan()
    yield pasang
    suara.kosongkan_simpanan()


def test_penanda_sumber_dan_spasi_dibuang():
    teks = "Hari 1, tubuh bagian atas:\n- Bench press, 3 set [S1].\n- Row [S1, S4]."
    assert suara.bersihkan(teks) == "Hari 1, tubuh bagian atas: - Bench press, 3 set. - Row."


def test_pcm_dibungkus_menjadi_wav_yang_sah():
    pcm = b"\x00\x01" * 2400
    with wave.open(io.BytesIO(suara.bungkus_wav(pcm, 24000))) as berkas:
        assert berkas.getnchannels() == 1
        assert berkas.getsampwidth() == 2
        assert berkas.getframerate() == 24000
        assert berkas.getnframes() == 2400


def test_laju_sampel_dibaca_dari_jenis_mime():
    assert suara.laju_dari_mime("audio/L16;codec=pcm;rate=16000") == 16000
    assert suara.laju_dari_mime("audio/L16") == suara.LAJU_SAMPEL_BAKU


def test_sintesis_mengembalikan_wav_dan_memakai_simpanan(klien):
    tiruan = klien(respons_audio(b"\x00\x00" * 100))
    pertama = suara.sintesis("Hari 1, istirahat [S1].")
    kedua = suara.sintesis("Hari 1, istirahat.")
    assert pertama[:4] == b"RIFF"
    assert kedua == pertama
    assert tiruan.panggilan == [(suara.MODEL_SUARA[0], "Hari 1, istirahat.")]


def test_wav_dari_model_tidak_dibungkus_ulang(klien):
    wav = suara.bungkus_wav(b"\x00\x00" * 10)
    klien(respons_audio(wav, "audio/wav"))
    assert suara.sintesis("Hari 2, istirahat.") == wav


def test_model_cadangan_dipakai_bila_model_utama_gagal(klien):
    tiruan = klien(RuntimeError("404 model tidak ditemukan"), respons_audio(b"\x00\x00"))
    assert suara.sintesis("Hari 3, istirahat.")[:4] == b"RIFF"
    assert [m for m, _ in tiruan.panggilan] == list(suara.MODEL_SUARA[:2])


def test_semua_model_gagal_menghasilkan_suara_tidak_tersedia(klien):
    klien(*[RuntimeError("kuota habis")] * len(suara.MODEL_SUARA))
    with pytest.raises(suara.SuaraTidakTersedia):
        suara.sintesis("Hari 4, istirahat.")


def test_tanpa_kunci_api_tidak_memanggil_model(monkeypatch):
    suara.kosongkan_simpanan()
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    with pytest.raises(suara.SuaraTidakTersedia):
        suara.sintesis("Hari 5, istirahat.")


def test_endpoint_suara_mengirim_audio_wav(klien):
    klien(respons_audio(b"\x00\x00" * 50))
    res = TestClient(web_app.app).post("/api/suara", json={"teks": "Hari 1, istirahat."})
    assert res.status_code == 200
    assert res.headers["content-type"] == "audio/wav"
    assert res.content[:4] == b"RIFF"


def test_endpoint_suara_membalas_503_saat_gagal(klien):
    klien(*[RuntimeError("kuota habis")] * len(suara.MODEL_SUARA))
    res = TestClient(web_app.app).post("/api/suara", json={"teks": "Hari 1, istirahat."})
    assert res.status_code == 503
    assert "error" in res.json()


def test_endpoint_suara_menolak_teks_kosong_dan_terlalu_panjang():
    client = TestClient(web_app.app)
    assert client.post("/api/suara", json={"teks": ""}).status_code == 422
    assert client.post("/api/suara", json={"teks": "a" * 2001}).status_code == 422


def test_transkripsi_mengirim_audio_dan_merapikan_teks(klien):
    tiruan = klien(SimpleNamespace(text=' "Saya pemula,\n mau hipertrofi 3 kali seminggu" '))
    teks = suara.transkripsi(b"RIFF-uji", "audio/wav")
    assert teks == "Saya pemula, mau hipertrofi 3 kali seminggu"
    model, isi = tiruan.panggilan[0]
    assert model == suara.MODEL_TRANSKRIPSI[0]
    assert isi[0].inline_data.data == b"RIFF-uji"
    assert isi[0].inline_data.mime_type == "audio/wav"
    assert isi[1] == suara.PERINTAH_TRANSKRIPSI


def test_transkripsi_beralih_ke_model_cadangan(klien):
    if len(suara.MODEL_TRANSKRIPSI) < 2:
        pytest.skip("hanya satu model transkripsi yang diatur")
    tiruan = klien(RuntimeError("503 sibuk"), SimpleNamespace(text="umur 24"))
    assert suara.transkripsi(b"RIFF") == "umur 24"
    assert [m for m, _ in tiruan.panggilan] == list(suara.MODEL_TRANSKRIPSI[:2])


def test_transkripsi_gagal_total_menghasilkan_suara_tidak_tersedia(klien):
    klien(*[RuntimeError("kuota habis")] * len(suara.MODEL_TRANSKRIPSI))
    with pytest.raises(suara.SuaraTidakTersedia):
        suara.transkripsi(b"RIFF")


def test_endpoint_transkripsi_mengembalikan_teks(klien):
    klien(SimpleNamespace(text="nyeri lutut kanan"))
    res = TestClient(web_app.app).post(
        "/api/transkripsi", content=b"RIFF-uji", headers={"Content-Type": "audio/wav"}
    )
    assert res.status_code == 200
    assert res.json() == {"teks": "nyeri lutut kanan"}


def test_endpoint_transkripsi_menolak_rekaman_kosong_dan_terlalu_besar(monkeypatch):
    client = TestClient(web_app.app)
    assert client.post("/api/transkripsi", content=b"").status_code == 422
    monkeypatch.setattr(suara, "BATAS_AUDIO_BYTE", 4)
    assert client.post("/api/transkripsi", content=b"RIFF-uji").status_code == 413


def test_endpoint_transkripsi_membalas_503_saat_gagal(klien):
    klien(*[RuntimeError("kuota habis")] * len(suara.MODEL_TRANSKRIPSI))
    res = TestClient(web_app.app).post("/api/transkripsi", content=b"RIFF-uji")
    assert res.status_code == 503
