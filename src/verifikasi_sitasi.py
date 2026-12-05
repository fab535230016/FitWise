"""Pemeriksaan sitasi sebelum rencana ditampilkan: setiap bagian kalimat bertanda dinilai terhadap dokumen yang dirujuknya.

Bagian yang tidak didukung dicarikan dokumen lain yang mendukungnya. Bila ada, penandanya dipindahkan.
Bila tidak ada, bagian itu dikembalikan sebagai masalah agar rencana disusun ulang. Bagian yang tetap
tidak didukung setelah penyusunan ulang dilepas penandanya sehingga tidak tampil sebagai rujukan.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import numpy as np

from src.citations import (
    MARKER_PATTERN, _jumlah_muncul, _normal, _seperti_nama_gerakan,
    buang_label_hari, marker_numbers, strip_source_markers,
)
from src.config import config

PUTUSAN = ("TIDAK_DIDUKUNG", "SEBAGIAN", "DIDUKUNG")


@dataclass
class Segmen:
    baris: int
    mulai: int
    akhir: int
    teks: str
    kalimat_utuh: str
    nomor: list[int]
    putusan: str | None = None
    alasan: str = ""
    nomor_baru: list[int] = field(default_factory=list)


def _rapikan(teks: str) -> str:
    return re.sub(r"^[\s\-•*,;:]+|[\s,;:]+$", "", teks or "")


def pecah_segmen(teks: str) -> list[Segmen]:
    """Pecah teks per baris, per kalimat, lalu per penanda, beserta posisi penandanya."""
    hasil = []
    for nomor_baris, baris in enumerate((teks or "").split("\n")):
        for k in re.finditer(r"[^.!?]+(?:[.!?]+|$)", baris):
            kalimat = k.group()
            grup = list(MARKER_PATTERN.finditer(kalimat))
            if not grup:
                continue
            utuh = _rapikan(strip_source_markers(kalimat))
            awal = 0
            for m in grup:
                bagian = kalimat[awal:m.start()] if len(grup) > 1 else kalimat
                potong = _rapikan(buang_label_hari(strip_source_markers(bagian))) or utuh
                awal = m.end()
                if len(re.sub(r"\W", "", potong)) < 3:
                    continue
                hasil.append(Segmen(
                    baris=nomor_baris,
                    mulai=k.start() + m.start(),
                    akhir=k.start() + m.end(),
                    teks=potong,
                    kalimat_utuh=utuh,
                    nomor=sorted(set(marker_numbers(m.group()))),
                ))
    return hasil


def _normalkan(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    n = np.linalg.norm(v)
    return v / n if n else v


POLA_RENTANG = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:sampai|hingga|s/d|-|\u2013|\u2014)\s*(\d+(?:[.,]\d+)?)", re.I)


def _skor_leksikal(teks_chunk: str, teks: str) -> int:
    """Skor kecocokan kata: pasangan kata, angka dua digit, rentang angka, dan persentase."""
    kata = re.findall(r"[a-z0-9]+", teks.lower())
    pasangan = {f"{a} {b}" for a, b in zip(kata, kata[1:]) if not (a.isdigit() and b.isdigit())}
    angka = {a for a in re.findall(r"\d+(?:[.,]\d+)?", teks) if len(a) >= 2}
    rapi = " " + " ".join(re.findall(r"[a-z0-9]+", teks_chunk.lower())) + " "
    skor = sum(1 for p in pasangan if f" {p} " in rapi)
    skor += sum(1 for a in angka if re.search(rf"(?<![\d.,]){re.escape(a)}(?![\d])", teks_chunk))
    for a, b in POLA_RENTANG.findall(teks):
        a, b = a.replace(",", "."), b.replace(",", ".")
        if re.search(rf"(?<![\d.]){re.escape(a)}\s*(?:-|\u2013|\u2014|to)\s*{re.escape(b)}(?![\d])", teks_chunk, re.I):
            skor += 3
    for p in re.findall(r"(\d+)\s*(?:persen|%)", teks, re.I):
        if re.search(rf"(?<!\d){p}\s*%", teks_chunk):
            skor += 2
    return skor


class PustakaChunk:
    def __init__(self, retriever, documents):
        self.retriever = retriever
        self.documents = documents
        self._cache: dict[int, tuple[list[str], np.ndarray]] = {}

    def dokumen(self, nomor: int) -> tuple[list[str], np.ndarray]:
        if nomor not in self._cache:
            pasangan = self.retriever.chunk_vectors(self.documents[nomor - 1].source)
            teks = [t for t, _ in pasangan]
            matriks = np.array([_normalkan(v) for _, v in pasangan]) if pasangan else np.zeros((0, 0))
            self._cache[nomor] = (teks, matriks)
        return self._cache[nomor]

    def kandidat(self, vektor: np.ndarray, teks: str, nomor_dokumen: list[int],
                 jumlah_kosinus: int, jumlah_leksikal: int) -> list[tuple[int, int, float]]:
        semua = []
        for n in nomor_dokumen:
            potongan, matriks = self.dokumen(n)
            if matriks.size == 0:
                continue
            skor = matriks @ vektor
            semua += [(float(skor[i]), n, i) for i in range(len(potongan))]
        semua.sort(reverse=True)
        terpilih = {(n, i) for _, n, i in semua[:jumlah_kosinus]}
        leksikal = sorted(
            ((_skor_leksikal(self.dokumen(n)[0][i], teks), n, i) for _, n, i in semua if (n, i) not in terpilih),
            reverse=True,
        )
        terpilih |= {(n, i) for s, n, i in leksikal[:jumlah_leksikal] if s > 0}
        return sorted((n, i, 0.0) for n, i in terpilih)


def _nilai_batch(segmen: list[Segmen], kandidat: list[list[tuple[int, int, float]]],
                 pustaka: PustakaChunk, judge_fn) -> list[dict]:
    kode: dict[tuple[int, int], str] = {}
    blok = []
    for daftar in kandidat:
        for n, i, _ in daftar:
            if (n, i) not in kode:
                kode[(n, i)] = f"K{len(kode) + 1}"
                blok.append(f"[{kode[(n, i)]} | Sumber {n}: {pustaka.documents[n - 1].source}]\n{pustaka.dokumen(n)[0][i]}")
    butir = [
        {"no": j + 1, "bagian": s.teks, "kalimat_lengkap": s.kalimat_utuh,
         "kutipan_yang_boleh_dipakai": [kode[(n, i)] for n, i, _ in daftar]}
        for j, (s, daftar) in enumerate(zip(segmen, kandidat))
    ]
    jawaban = judge_fn(json.dumps(butir, ensure_ascii=False, indent=1), "\n\n".join(blok))
    hasil = {}
    for item in (jawaban.get("hasil") if isinstance(jawaban, dict) else jawaban) or []:
        try:
            no = int(item.get("no"))
        except (TypeError, ValueError, AttributeError):
            continue
        putusan = str(item.get("putusan", "")).strip().upper().replace(" ", "_")
        if putusan not in PUTUSAN:
            continue
        sumber = None
        k = str(item.get("kutipan") or "").strip().upper()
        for (n, i), kd in kode.items():
            if kd == k:
                sumber = n
        hasil[no] = {"putusan": putusan, "alasan": str(item.get("alasan", "")), "sumber": sumber}
    return [hasil.get(j + 1, {"putusan": None, "alasan": "tidak dinilai", "sumber": None}) for j in range(len(segmen))]


def _kunci(s: Segmen) -> tuple[str, tuple[int, ...]]:
    return re.sub(r"\s+", " ", s.teks.lower()).strip(" ."), tuple(s.nomor)


def nilai_segmen(segmen: list[Segmen], documents, retriever, judge_fn, lintas_dokumen: bool = False) -> None:
    """Nilai segmen unik sekali saja, lalu salin hasilnya ke segmen yang isinya sama agar putusannya konsisten."""
    kelompok: dict[tuple, list[Segmen]] = {}
    for s in segmen:
        kelompok.setdefault(_kunci(s), []).append(s)
    wakil = [anggota[0] for anggota in kelompok.values()]
    _nilai_unik(wakil, documents, retriever, judge_fn, lintas_dokumen)
    for anggota in kelompok.values():
        for s in anggota[1:]:
            s.putusan, s.alasan, s.nomor_baru = anggota[0].putusan, anggota[0].alasan, list(anggota[0].nomor_baru)


def _nilai_unik(segmen: list[Segmen], documents, retriever, judge_fn, lintas_dokumen: bool) -> None:
    if not segmen:
        return
    pustaka = PustakaChunk(retriever, documents)
    vektor = [_normalkan(v) for v in retriever.embed_texts([s.teks for s in segmen])]
    semua_nomor = list(range(1, len(documents) + 1))
    kandidat = []
    for s, v in zip(segmen, vektor):
        sah = [n for n in s.nomor if 1 <= n <= len(documents)]
        cari = [n for n in semua_nomor if n not in sah] if lintas_dokumen else sah
        kandidat.append(pustaka.kandidat(v, s.teks, cari, config.SITASI_CHUNK_KOSINUS,
                                         config.SITASI_CHUNK_LEKSIKAL) if cari else [])
    ukuran = config.SITASI_UKURAN_BATCH
    for awal in range(0, len(segmen), ukuran):
        bagian = [(s, k) for s, k in zip(segmen[awal:awal + ukuran], kandidat[awal:awal + ukuran]) if k]
        if not bagian:
            continue
        hasil = _nilai_batch([s for s, _ in bagian], [k for _, k in bagian], pustaka, judge_fn)
        for (s, _), h in zip(bagian, hasil):
            if lintas_dokumen:
                if h["putusan"] == "DIDUKUNG" and h["sumber"]:
                    s.nomor_baru = [h["sumber"]]
                    s.putusan = "DIDUKUNG"
                    s.alasan = h["alasan"]
            else:
                s.putusan, s.alasan = h["putusan"], h["alasan"]


def terapkan(teks: str, segmen: list[Segmen], lepas_yang_gagal: bool) -> str:
    baris = (teks or "").split("\n")
    per_baris: dict[int, list[Segmen]] = {}
    for s in segmen:
        per_baris.setdefault(s.baris, []).append(s)
    for b, daftar in per_baris.items():
        isi = baris[b]
        for s in sorted(daftar, key=lambda x: x.mulai, reverse=True):
            if s.nomor_baru:
                pengganti = "[" + ", ".join(f"S{n}" for n in s.nomor_baru) + "]"
            elif lepas_yang_gagal and s.putusan in ("TIDAK_DIDUKUNG", "SEBAGIAN"):
                isi = isi[:s.mulai].rstrip(" ") + isi[s.akhir:]
                continue
            else:
                continue
            isi = isi[:s.mulai] + pengganti + isi[s.akhir:]
        baris[b] = isi
    return "\n".join(baris)


def nilai_nama_gerakan(segmen: list[Segmen], documents) -> list[Segmen]:
    """Nama gerakan dinilai dengan pencocokan teks: didukung bila namanya tercantum pada dokumen yang dirujuk.

    Bila tidak tercantum, penanda dipindahkan ke dokumen jalur gerakan yang memuatnya, lalu ke dokumen lain
    dengan kemunculan terbanyak. Segmen yang bukan nama gerakan dikembalikan untuk dinilai judge.
    """
    isi = [_normal(getattr(d, "full_text", "") or "") for d in documents]
    gerakan = [
        i + 1 for i, d in enumerate(documents)
        if any(k.lower() in (getattr(d, "source", "") or "").lower() for k in config.MOVEMENT_DOCUMENT_KEYWORDS)
    ]
    sisa = []
    for s in segmen:
        if not _seperti_nama_gerakan(s.teks):
            sisa.append(s)
            continue
        sah = [n for n in s.nomor if 1 <= n <= len(isi)]
        if any(_jumlah_muncul(s.teks, isi[n - 1]) for n in sah):
            s.putusan, s.alasan = "DIDUKUNG", "Nama gerakan tercantum pada dokumen yang dirujuk."
            continue
        tujuan = [n for n in gerakan if _jumlah_muncul(s.teks, isi[n - 1])]
        if not tujuan:
            hitung = sorted(((_jumlah_muncul(s.teks, t), i + 1) for i, t in enumerate(isi)), reverse=True)
            tujuan = [n for c, n in hitung[:1] if c > 0]
        if tujuan:
            s.putusan, s.nomor_baru = "DIDUKUNG", [tujuan[0]]
            s.alasan = "Nama gerakan tercantum pada dokumen lain, penanda dipindahkan."
        else:
            s.putusan, s.alasan = "TIDAK_DIDUKUNG", "Nama gerakan tidak tercantum pada dokumen mana pun."
    return sisa


def periksa_sitasi(teks: str, documents, retriever, judge_fn) -> list[Segmen]:
    """Nilai setiap bagian bertanda, lalu cari dokumen lain untuk bagian yang tidak didukung dokumen rujukannya."""
    segmen = pecah_segmen(teks)
    lainnya = nilai_nama_gerakan(segmen, documents)
    nilai_segmen(lainnya, documents, retriever, judge_fn)
    gagal = [s for s in lainnya if s.putusan != "DIDUKUNG"]
    nilai_segmen(gagal, documents, retriever, judge_fn, lintas_dokumen=True)
    return segmen


def selesaikan(teks: str, segmen: list[Segmen]) -> str:
    """Pindahkan penanda yang salah alamat dan lepas penanda yang tetap tidak didukung dokumen."""
    return terapkan(teks, segmen, lepas_yang_gagal=True)


def masalah(segmen: list[Segmen]) -> list[str]:
    """Daftar bagian yang tidak atau hanya sebagian didukung, beserta alasan pemeriksa sebagai petunjuk perbaikan."""
    hasil = []
    for s in segmen:
        if s.putusan not in ("TIDAK_DIDUKUNG", "SEBAGIAN") or s.nomor_baru:
            continue
        status = "hanya sebagian didukung" if s.putusan == "SEBAGIAN" else "tidak didukung"
        hasil.append(
            f"\"{s.teks}\" (dirujuk ke [{', '.join('S' + str(n) for n in s.nomor)}]) {status}. "
            f"Catatan pemeriksa: {s.alasan or '-'}"
        )
    return list(dict.fromkeys(hasil))


def ringkas(segmen: list[Segmen]) -> dict:
    return {
        "jumlah": len(segmen),
        "didukung": sum(1 for s in segmen if s.putusan == "DIDUKUNG" and not s.nomor_baru),
        "dipindahkan": sum(1 for s in segmen if s.nomor_baru),
        "tidak_didukung": sum(1 for s in segmen if s.putusan in ("TIDAK_DIDUKUNG", "SEBAGIAN")),
        "tidak_dinilai": sum(1 for s in segmen if s.putusan is None),
    }
