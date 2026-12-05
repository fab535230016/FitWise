"""Penanda sumber pada rencana latihan dan pemetaannya ke dokumen."""

from __future__ import annotations
import re


MARKER_PATTERN = re.compile(r"\[S\d{1,2}(?:\s*,\s*S?\d{1,2})*\]")


def count_sentences_with_marker(plan: str,
                                sources: list[str] | None = None) -> tuple[int, int]:
    """Hitung kalimat bertanda sumber sah dibanding seluruh kalimat isi.

    Baris yang hanya berisi judul atau penutup singkat diabaikan agar
    rasionya mencerminkan kalimat rekomendasi, bukan sapaan.

    Bila daftar sumber diberikan, penanda di luar jangkauan seperti [S7]
    saat hanya tiga dokumen terambil tidak dihitung sebagai bersumber.
    Tanpa daftar sumber, seluruh penanda dianggap sah.
    """
    if not plan:
        return 0, 0
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", plan) if len(s.strip()) > 25]

    def bersumber(kalimat: str) -> bool:
        nomor = [n for m in MARKER_PATTERN.findall(kalimat) for n in marker_numbers(m)]
        if not nomor:
            return False
        if sources is None:
            return True
        return any(1 <= n <= len(sources) for n in nomor)

    return sum(1 for s in sentences if bersumber(s)), len(sentences)


def build_citation_map(plan: str, sources: list[str]) -> list[dict]:
    """Petakan setiap penanda yang dipakai ke nama berkas sumbernya."""
    citations = []
    for number in used_marker_numbers(plan):
        index = number - 1
        citations.append({
            "marker": f"S{number}",
            "number": number,
            "source": sources[index] if 0 <= index < len(sources) else None,
            "valid": 0 <= index < len(sources),
        })
    return citations


def used_marker_numbers(text: str) -> list[int]:
    """Nomor sumber yang muncul pada teks, urut dan tanpa pengulangan."""
    if not text:
        return []
    return sorted({n for m in MARKER_PATTERN.findall(text) for n in marker_numbers(m)})


def marker_numbers(marker: str) -> list[int]:
    """Nomor sumber pada satu penanda, termasuk penanda gabungan seperti [S1, S3]."""
    return [int(n) for n in re.findall(r"\d{1,2}", marker)]


def strip_source_markers(text: str) -> str:
    """Buang penanda sumber agar teks dapat dinilai setara dengan lengan lain."""
    if not text:
        return text
    cleaned = MARKER_PATTERN.sub("", text)
    cleaned = cleaned.replace("[tanpa rujukan]", "")
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,;:!?])", r"\1", cleaned)
    return cleaned.strip()


POLA_LABEL_HARI = re.compile(r"^\s*hari\b[^:\n]{0,80}:\s*", re.I)
PANJANG_NAMA_MAKSIMUM = 50
KATA_NAMA_MAKSIMUM = 5


def buang_label_hari(teks: str) -> str:
    """Buang label penataan seperti "Hari 1, tubuh bagian bawah:" di awal teks."""
    return POLA_LABEL_HARI.sub("", teks or "", count=1)


def _posisi_daftar(mentah: str, awal_baris: bool, baris: str) -> bool:
    if POLA_LABEL_HARI.match(mentah):
        return True
    if re.match(r"^\s*(,|;|dan\s|atau\s|serta\s)", mentah, re.I):
        return True
    return awal_baris and bool(re.match(r"^\s*[-\u2022*]\s", baris))


def _rapikan_nama(teks: str) -> str:
    teks = buang_label_hari(teks)
    teks = re.sub(r"^[\s,;:\-•*]+", "", teks)
    teks = re.sub(r"^(dan|atau|serta)\s+", "", teks, flags=re.I)
    return re.sub(r"[\s,;:.]+$", "", teks)


def _seperti_nama_gerakan(teks: str) -> bool:
    if not teks or len(teks) > PANJANG_NAMA_MAKSIMUM or re.search(r"\d", teks):
        return False
    if not re.fullmatch(r"[A-Za-z][A-Za-z\s\-/()']*", teks):
        return False
    return 1 <= len(teks.split()) <= KATA_NAMA_MAKSIMUM


def _normal(teks: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[-‐-―]", " ", (teks or "").lower())).strip()


def _varian_nama(nama: str) -> set[str]:
    dasar = _normal(nama)
    varian = {dasar}
    kata = dasar.split()
    if kata and kata[-1].endswith("es") and len(kata[-1]) > 4:
        varian.add(" ".join(kata[:-1] + [kata[-1][:-2]]))
    if kata and kata[-1].endswith("s") and len(kata[-1]) > 3:
        varian.add(" ".join(kata[:-1] + [kata[-1][:-1]]))
    varian |= {v + akhiran for v in list(varian) for akhiran in ("s", "es")}
    varian |= {v.replace(" ", "") for v in list(varian) if " " in v}
    return varian


def _jumlah_muncul(nama: str, teks_dokumen: str) -> int:
    rapat = teks_dokumen.replace(" ", "")
    total = 0
    for v in _varian_nama(nama):
        sumber = rapat if " " not in v and v not in teks_dokumen else teks_dokumen
        total += len(re.findall(rf"(?<![a-z]){re.escape(v)}(?![a-z])", sumber))
    return total


def koreksi_penanda_gerakan(teks: str, documents, kata_kunci_gerakan: tuple[str, ...] = ()) -> tuple[str, list[dict]]:
    """Pindahkan penanda nama gerakan ke dokumen jalur gerakan bila dokumen yang dirujuk tidak memuat nama itu.

    Hanya bagian pendek berisi nama gerakan di dalam daftar, tanpa angka, yang diperiksa.
    Penanda hanya dipindahkan ke dokumen yang namanya cocok dengan kata kunci jalur gerakan
    dan memang memuat nama gerakan tersebut. Selain itu penanda dibiarkan apa adanya agar
    tetap terdeteksi pada verifikasi.
    """
    if not teks or not documents:
        return teks, []
    isi = [_normal(getattr(d, "full_text", "") or "") for d in documents]
    gerakan = [
        i + 1 for i, d in enumerate(documents)
        if any(k.lower() in (getattr(d, "source", "") or "").lower() for k in kata_kunci_gerakan)
    ]
    koreksi: list[dict] = []
    baris_baru = []
    for baris in teks.split("\n"):
        hasil, awal = [], 0
        for m in MARKER_PATTERN.finditer(baris):
            mentah = baris[awal:m.start()]
            nama = _rapikan_nama(mentah)
            penanda = m.group()
            if _posisi_daftar(mentah, awal == 0, baris) and _seperti_nama_gerakan(nama):
                nomor = [n for n in marker_numbers(penanda) if 1 <= n <= len(isi)]
                if nomor and not any(_jumlah_muncul(nama, isi[n - 1]) for n in nomor):
                    tujuan = [n for n in gerakan if _jumlah_muncul(nama, isi[n - 1])]
                    if tujuan:
                        penanda = f"[S{tujuan[0]}]"
                    koreksi.append({
                        "nama": nama,
                        "dari": m.group(),
                        "menjadi": penanda if tujuan else None,
                        "sumber": getattr(documents[tujuan[0] - 1], "source", None) if tujuan else None,
                    })
            hasil.append(baris[awal:m.start()] + penanda)
            awal = m.end()
        hasil.append(baris[awal:])
        baris_baru.append("".join(hasil))
    return "\n".join(baris_baru), koreksi
