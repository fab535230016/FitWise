"""Verifikasi penanda sumber dengan membandingkan vektor kalimat dan vektor chunk dokumen yang dirujuk."""

from __future__ import annotations

import re

import numpy as np

from src.citations import MARKER_PATTERN, buang_label_hari, marker_numbers, strip_source_markers


PANJANG_KALIMAT_MINIMUM = 25


PANJANG_CUPLIKAN = 300


def verifikasi_penanda(teks: str, documents, retriever) -> list[dict]:
    """Untuk setiap penanda, cari chunk paling mirip pada dokumen yang dirujuk dan bandingkan dengan dokumen lain."""
    daftar = segmen_bertanda(teks)
    if not daftar or not documents:
        return []
    dokumen = _matriks_dokumen(documents, retriever)
    vektor_kalimat = retriever.embed_texts([s["teks"] for s in daftar])
    hasil = []
    for segmen, vektor in zip(daftar, vektor_kalimat):
        kalimat, nomor_dirujuk, utuh = segmen["teks"], segmen["nomor"], segmen["kalimat_utuh"]
        vektor = _normalkan(vektor)
        skor_per_dokumen = {}
        for nomor, (_, _, matriks) in dokumen.items():
            terbaik = _skor_terbaik(matriks, vektor)
            if terbaik is not None:
                skor_per_dokumen[nomor] = terbaik
        for nomor in nomor_dirujuk:
            if nomor not in skor_per_dokumen:
                hasil.append({
                    "kalimat": kalimat,
                    "kalimat_utuh": utuh,
                    "penanda": f"S{nomor}",
                    "sumber": None,
                    "valid": False,
                })
                continue
            skor, indeks = skor_per_dokumen[nomor]
            pesaing = [(m, s) for m, (s, _) in skor_per_dokumen.items() if m != nomor]
            pembanding = max(pesaing, key=lambda x: x[1]) if pesaing else None
            sumber, teks_chunk, _ = dokumen[nomor]
            hasil.append({
                "kalimat": kalimat,
                "kalimat_utuh": utuh,
                "penanda": f"S{nomor}",
                "sumber": sumber,
                "valid": True,
                "kemiripan": round(skor, 4),
                "chunk_index": indeks,
                "cuplikan": teks_chunk[indeks][:PANJANG_CUPLIKAN],
                "pembanding": f"S{pembanding[0]}" if pembanding else None,
                "kemiripan_pembanding": round(pembanding[1], 4) if pembanding else None,
                "paling_mirip": pembanding is None or skor >= pembanding[1],
            })
    return hasil


def kalimat_bertanda(teks: str) -> list[tuple[str, list[int]]]:
    """Ambil bagian teks yang memuat penanda beserta nomor sumbernya, dengan penanda dibuang dari teks."""
    return [(s["teks"], s["nomor"]) for s in segmen_bertanda(teks)]


def segmen_bertanda(teks: str) -> list[dict]:
    """Pecah teks per baris dan per kalimat, lalu per penanda bila satu kalimat memuat beberapa penanda.

    Bagian yang dinilai untuk sebuah penanda adalah teks tepat sebelum penanda itu,
    sehingga nama gerakan dan angka yang dirujuk ke sumber berbeda dinilai terpisah.
    """
    hasil = []
    for baris in (teks or "").splitlines():
        for kalimat in re.split(r"(?<=[.!?])\s+", baris):
            kalimat = kalimat.strip()
            if len(kalimat) <= PANJANG_KALIMAT_MINIMUM:
                continue
            grup = list(MARKER_PATTERN.finditer(kalimat))
            if not grup:
                continue
            utuh = _rapikan(strip_source_markers(kalimat))
            if len(grup) == 1:
                hasil.append({"teks": _rapikan(buang_label_hari(utuh)) or utuh, "kalimat_utuh": utuh,
                              "nomor": sorted(set(marker_numbers(grup[0].group())))})
                continue
            awal = 0
            milik_kalimat = []
            for m in grup:
                potong = _rapikan(buang_label_hari(strip_source_markers(kalimat[awal:m.end()])))
                awal = m.end()
                nomor = set(marker_numbers(m.group()))
                if len(potong) < 3 and milik_kalimat:
                    milik_kalimat[-1]["nomor"] = sorted(set(milik_kalimat[-1]["nomor"]) | nomor)
                    continue
                if len(potong) < 3:
                    continue
                milik_kalimat.append({"teks": potong, "kalimat_utuh": utuh, "nomor": sorted(nomor)})
            hasil.extend(milik_kalimat)
    return hasil


def _rapikan(teks: str) -> str:
    return re.sub(r"^[\s\-\u2022*,;:]+|[\s,;:]+$", "", teks or "")


def _matriks_dokumen(documents, retriever) -> dict[int, tuple[str, list[str], np.ndarray]]:
    hasil = {}
    for nomor, dokumen in enumerate(documents, start=1):
        pasangan = retriever.chunk_vectors(dokumen.source)
        teks = [t for t, _ in pasangan]
        matriks = np.array([_normalkan(v) for _, v in pasangan]) if pasangan else np.zeros((0, 0))
        hasil[nomor] = (dokumen.source, teks, matriks)
    return hasil


def _normalkan(vektor) -> np.ndarray:
    v = np.asarray(vektor, dtype=float)
    panjang = np.linalg.norm(v)
    return v / panjang if panjang else v


def _skor_terbaik(matriks: np.ndarray, vektor: np.ndarray) -> tuple[float, int] | None:
    if matriks.size == 0:
        return None
    skor = matriks @ vektor
    indeks = int(np.argmax(skor))
    return float(skor[indeks]), indeks


def ringkas_verifikasi(hasil: list[dict]) -> dict:
    """Ringkasan untuk antarmuka dan evaluasi: jumlah penanda, rata-rata kemiripan, dan jumlah yang paling mirip."""
    valid = [h for h in hasil if h.get("valid")]
    if not valid:
        return {"jumlah_penanda": len(hasil), "jumlah_valid": 0, "rata_kemiripan": None,
                "jumlah_paling_mirip": 0}
    return {
        "jumlah_penanda": len(hasil),
        "jumlah_valid": len(valid),
        "rata_kemiripan": round(sum(h["kemiripan"] for h in valid) / len(valid), 4),
        "jumlah_paling_mirip": sum(1 for h in valid if h["paling_mirip"]),
    }
