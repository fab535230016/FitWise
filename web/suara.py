"""Fitur suara: transkripsi ucapan pengguna dan pembacaan jadwal latihan per hari memakai Gemini."""

from __future__ import annotations

import io
import os
import re
import wave
from collections import OrderedDict
from threading import Lock

from src.config import config

MODEL_SUARA: tuple[str, ...] = tuple(
    nama.strip()
    for nama in os.getenv(
        "FITWISE_TTS_MODELS", "gemini-3.8-flash-tts,gemini-3.8-flash-lite-tts"
    ).split(",")
    if nama.strip()
)
MODEL_TRANSKRIPSI: tuple[str, ...] = tuple(
    nama.strip()
    for nama in os.getenv(
        "FITWISE_STT_MODELS",
        ",".join(m for m in (config.GEMINI_MODEL, config.GEMINI_FALLBACK_MODEL) if m),
    ).split(",")
    if nama.strip()
)
NAMA_SUARA = os.getenv("FITWISE_TTS_VOICE", "Kore")
KODE_BAHASA = "id-ID"
LAJU_SAMPEL_BAKU = 24000
BATAS_KARAKTER = 2000
BATAS_SIMPANAN = 64
BATAS_WAKTU_MS = 60000
BATAS_AUDIO_BYTE = 5 * 1024 * 1024

PERINTAH_TRANSKRIPSI = (
    "Tuliskan ulang ucapan pada rekaman ini persis seperti yang diucapkan. "
    "Pembicara umumnya memakai bahasa Indonesia sehari-hari yang bercampur istilah "
    "bahasa Inggris, dan sedang meminta program latihan beban. Tulis istilah latihan "
    "dengan ejaan yang benar, misalnya hipertrofi, squat, bench press, deadlift, set, "
    "dan repetisi, serta tulis angka sebagai digit. Jangan menjawab, menambahkan, "
    "merangkum, atau memperbaiki isi ucapan. Bila tidak ada ucapan yang jelas, "
    "kembalikan teks kosong. Keluarkan hanya teks transkripnya."
)

PENANDA_SUMBER = re.compile(r"\s*\[S\d{1,2}(?:\s*,\s*S?\d{1,2})*\]")


class SuaraTidakTersedia(RuntimeError):
    """Suara AI gagal dibuat, sehingga antarmuka beralih ke suara bawaan peramban."""


_simpanan: OrderedDict[str, bytes] = OrderedDict()
_kunci = Lock()
_klien = None


def bersihkan(teks: str) -> str:
    """Buang penanda sumber dan spasi berlebih agar yang dibacakan hanya isi jadwal."""
    teks = PENANDA_SUMBER.sub("", teks or "")
    teks = re.sub(r"\s+([.,;:])", r"\1", teks)
    return re.sub(r"\s+", " ", teks).strip()[:BATAS_KARAKTER]


def laju_dari_mime(mime: str | None) -> int:
    cocok = re.search(r"rate=(\d+)", mime or "")
    return int(cocok.group(1)) if cocok else LAJU_SAMPEL_BAKU


def bungkus_wav(pcm: bytes, laju: int = LAJU_SAMPEL_BAKU) -> bytes:
    """Bungkus PCM 16 bit mono menjadi berkas WAV agar dapat diputar peramban."""
    wadah = io.BytesIO()
    with wave.open(wadah, "wb") as berkas:
        berkas.setnchannels(1)
        berkas.setsampwidth(2)
        berkas.setframerate(laju)
        berkas.writeframes(pcm)
    return wadah.getvalue()


def _klien_genai():
    global _klien
    if _klien is None:
        from google import genai
        from google.genai import types

        _klien = genai.Client(
            api_key=config.GEMINI_API_KEY,
            http_options=types.HttpOptions(timeout=BATAS_WAKTU_MS),
        )
    return _klien


def _audio_dari_respons(respons) -> bytes:
    for kandidat in respons.candidates or []:
        for bagian in (kandidat.content.parts if kandidat.content else None) or []:
            data = bagian.inline_data
            if data is not None and data.data:
                if data.data[:4] == b"RIFF":
                    return data.data
                return bungkus_wav(data.data, laju_dari_mime(data.mime_type))
    raise SuaraTidakTersedia("Respons model tidak memuat audio.")


def _ambil_simpanan(teks: str) -> bytes | None:
    with _kunci:
        audio = _simpanan.get(teks)
        if audio is not None:
            _simpanan.move_to_end(teks)
        return audio


def _simpan(teks: str, audio: bytes) -> None:
    with _kunci:
        _simpanan[teks] = audio
        _simpanan.move_to_end(teks)
        while len(_simpanan) > BATAS_SIMPANAN:
            _simpanan.popitem(last=False)


def kosongkan_simpanan() -> None:
    with _kunci:
        _simpanan.clear()


def sintesis(teks: str) -> bytes:
    """Ubah teks jadwal satu hari menjadi audio WAV, memakai simpanan bila teksnya sama."""
    teks = bersihkan(teks)
    if not teks:
        raise SuaraTidakTersedia("Tidak ada teks yang bisa dibacakan.")

    audio = _ambil_simpanan(teks)
    if audio is not None:
        return audio

    if not config.GEMINI_API_KEY:
        raise SuaraTidakTersedia("GEMINI_API_KEY belum diset.")

    from google.genai import types

    pengaturan = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(
            language_code=KODE_BAHASA,
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=NAMA_SUARA)
            ),
        ),
    )

    galat_terakhir: Exception | None = None
    for model in MODEL_SUARA:
        try:
            respons = _klien_genai().models.generate_content(
                model=model, contents=teks, config=pengaturan
            )
            audio = _audio_dari_respons(respons)
        except Exception as e:
            galat_terakhir = e
            continue
        _simpan(teks, audio)
        return audio

    raise SuaraTidakTersedia(f"Suara AI belum dapat dibuat: {galat_terakhir}")


def transkripsi(audio: bytes, jenis: str = "audio/wav") -> str:
    """Ubah rekaman suara pengguna menjadi teks pesan memakai model Gemini."""
    if not audio:
        raise SuaraTidakTersedia("Rekaman kosong.")
    if not config.GEMINI_API_KEY:
        raise SuaraTidakTersedia("GEMINI_API_KEY belum diset.")

    from google.genai import types

    isi = [types.Part.from_bytes(data=audio, mime_type=jenis), PERINTAH_TRANSKRIPSI]
    pengaturan = types.GenerateContentConfig(temperature=0)

    galat_terakhir: Exception | None = None
    for model in MODEL_TRANSKRIPSI:
        try:
            respons = _klien_genai().models.generate_content(
                model=model, contents=isi, config=pengaturan
            )
        except Exception as e:
            galat_terakhir = e
            continue
        return re.sub(r"\s+", " ", respons.text or "").strip().strip('"')

    raise SuaraTidakTersedia(f"Rekaman belum dapat diubah menjadi teks: {galat_terakhir}")
