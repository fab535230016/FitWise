"""Konfigurasi terpusat untuk RAG pipeline."""

import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_api_keys() -> list[str]:
    """Kumpulkan API key Gemini dari .env, urutan = urutan pemakaian.

    Beberapa key boleh ditulis dipisah koma, baik di GEMINI_API_KEY maupun
    GEMINI_API_KEYS. Key pertama dipakai duluan, sisanya cadangan.
    """
    raw = os.getenv("GEMINI_API_KEY", "").split(",") + os.getenv("GEMINI_API_KEYS", "").split(",")
    keys: list[str] = []
    for k in raw:
        k = k.strip()
        if k and k not in keys:
            keys.append(k)
    return keys

VALID_ARMS = ("rag", "baseline", "context_only", "instruction_only")
VALID_CONTEXT_MODES = ("full_document", "retrieved_chunks")
VALID_RETRIEVAL_MODES = ("tiga_jalur", "tunggal")

ARM_DESIGN: dict[str, tuple[bool, bool]] = {
    "rag": (True, True),
    "baseline": (False, False),
    "context_only": (True, False),
    "instruction_only": (False, True),
}


@dataclass
class Config:
    EMBEDDING_MODEL: str = "BAAI/bge-m3"
    EMBEDDING_DEVICE: str = "cpu"
    EMBEDDING_USE_FP16: bool = False

    CHROMA_DB_PATH: str = str(BASE_DIR / "data" / "chroma_db")
    COLLECTION_NAME: str = "sports_science_kb"
    KNOWLEDGE_BASE_DIR: str = str(BASE_DIR / "data" / "knowledge_base")
    FEEDBACK_PATH: str = str(BASE_DIR / "data" / "feedback.jsonl")

    EXERCISE_CATALOG_PATH: str = str(BASE_DIR / "data" / "gerakan" / "katalog_gerakan.json")
    EXERCISE_MEDIA_DIR: str = str(BASE_DIR / "web" / "static" / "gerakan")
    EXERCISE_MEDIA_URL_PREFIX: str = "/static/gerakan"
    MAX_EXERCISE_MEDIA: int = 12

    GEMINI_MODEL: str = "gemini-3.1-flash-lite"
    GEMINI_FALLBACK_MODEL: str | None = "gemini-3.6-flash"
    EVAL_JUDGE_MODEL: str | None = None
    GEMINI_API_KEYS: list[str] = field(default_factory=_load_api_keys)
    GEMINI_API_KEY: str = field(default_factory=lambda: (_load_api_keys() or [""])[0])

    CHUNK_SIZE: int = 800
    CHUNK_OVERLAP: int = 150
    DROP_REFERENCE_CHUNKS: bool = True

    TOP_K: int = 5
    TOP_K_CHUNKS_FOR_RANKING: int = 10
    MAX_CONDITIONAL_DOCUMENTS: int = 4
    CORE_DOCUMENT_KEYWORDS: tuple[str, ...] = (
        "acsm",
        "sports_medicine_position",
        "currier",
        "prinsip_dasar_rt",
    )

    RETRIEVAL_MODE: str = "tiga_jalur"
    PRINCIPLE_DOCUMENT_KEYWORDS: tuple[str, ...] = (
        "fspor-06-1429789",
        "fspor.2024.1429789",
        "s40279-017-0788-x",
        "s40279-022-01784-y",
    )
    SEX_DOCUMENT_KEYWORDS: tuple[str, ...] = (
        "s11332-026-01650-8",
    )
    MOVEMENT_DOCUMENT_KEYWORDS: tuple[str, ...] = (
        "ijerph-19-12710",
        "katalog_gerakan",
    )
    INJURY_BODY_PARTS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
        ("pergelangan kaki",
         (r"pergelangan\s+kaki", r"\bankle\b", r"engkel"),
         ("journal.pone.0262023",)),
        ("ligamen lutut",
         (r"\bacl\b", r"anterior\s+cruciate", r"ligamen\s+(?:krusiatum|cruciate)"),
         ("fspor-06-1416690",)),
        ("lutut",
         (r"lutut", r"\bknee\b", r"patellofemoral", r"tempurung"),
         ("s13102-025-01297-x", "fresc-6-1641054")),
        ("bahu",
         (r"bahu", r"shoulder", r"rotator\s*cuff"),
         ("fbioe-13-1560597",)),
        ("punggung bawah",
         (r"punggung(?!\s*atas)", r"pinggang", r"low\s*back"),
         ("s10926-023-10124-4",)),
        ("siku",
         (r"siku", r"elbow", r"epi[ck]ondil"),
         ("jcm-10-03968",)),
        ("pinggul",
         (r"pinggul", r"\bhip\b", r"gluteal", r"tro[ck]hanter"),
         ("s41598-024-53283-x",)),
        ("leher",
         (r"leher", r"\bneck\b"),
         ("s12891-023-06930-9",)),
    )
    INJURY_LEBIH_SPESIFIK: dict[str, tuple[str, ...]] = field(
        default_factory=lambda: {"ligamen lutut": ("lutut",)}
    )
    INJURY_DOCUMENTS_PER_INJURY: int = 1
    INJURY_MAX_DISTANCE: float | None = None

    USIA_MINIMUM: int = 18
    
    COMPLIANCE_MAX_REVISIONS: int = 2

    SITASI_PERIKSA_AKTIF: bool = True
    SITASI_MAKS_REVISI: int = 1
    SITASI_UKURAN_BATCH: int = 12
    SITASI_CHUNK_KOSINUS: int = 5
    SITASI_CHUNK_LEKSIKAL: int = 2
    SITASI_TEMPERATURE: float = 0.0

    DIALOGUE_TEMPERATURE: float = 0.1
    GENERATION_TEMPERATURE: float = 0.2
    COMPLIANCE_TEMPERATURE: float = 0.0
    GENERATION_SEED: int | None = 42

    RETRY_MAX_ATTEMPTS: int = 6
    RETRY_BASE_DELAY_SECONDS: float = 2.0
    RETRY_MAX_DELAY_SECONDS: float = 60.0
    RETRY_ATTEMPTS_INTERAKTIF: int = 3
    RETRY_DELAY_INTERAKTIF_SECONDS: float = 8.0
    API_PACING_DELAY_SECONDS: int = 30

    EVAL_ARMS: tuple[str, ...] = ("rag", "baseline", "context_only")
    EVAL_CONTEXT_MODE: str = "full_document"
    EVAL_CHUNKS_PER_DOCUMENT: int = 8
    EVAL_SCENARIO_LIMIT: int | None = None

    @property
    def MAX_DOCUMENTS(self) -> int:
        return self.MAX_CONDITIONAL_DOCUMENTS


config = Config()


def validate_config() -> list[str]:
    """Kumpulkan peringatan konfigurasi tanpa menghentikan program."""
    warnings = []

    if not config.GEMINI_API_KEY:
        warnings.append(
            "GEMINI_API_KEY belum diset. Buat file .env (copy dari .env.example) "
            "dan isi API key dari https://aistudio.google.com/apikey"
        )

    if not Path(config.KNOWLEDGE_BASE_DIR).exists():
        warnings.append(f"Folder knowledge base belum ada: {config.KNOWLEDGE_BASE_DIR}")

    if not Path(config.EXERCISE_CATALOG_PATH).exists():
        warnings.append(
            "Katalog ilustrasi gerakan belum ada. Jalankan "
            "`python3 -m scripts.siapkan_gerakan` supaya rencana latihan bisa "
            "dilengkapi gambar tata cara gerakan."
        )

    unknown_arms = [a for a in config.EVAL_ARMS if a not in VALID_ARMS]
    if unknown_arms:
        warnings.append(
            f"EVAL_ARMS memuat lengan yang tidak dikenal: {unknown_arms}. "
            f"Pilihan yang sah: {list(VALID_ARMS)}"
        )

    if "rag" not in config.EVAL_ARMS:
        warnings.append("EVAL_ARMS tidak memuat 'rag', tidak ada yang bisa dibandingkan.")

    if config.RETRIEVAL_MODE not in VALID_RETRIEVAL_MODES:
        warnings.append(
            f"RETRIEVAL_MODE tidak dikenal: {config.RETRIEVAL_MODE}. "
            f"Pilihan yang sah: {list(VALID_RETRIEVAL_MODES)}"
        )

    if config.EVAL_CONTEXT_MODE not in VALID_CONTEXT_MODES:
        warnings.append(
            f"EVAL_CONTEXT_MODE tidak dikenal: {config.EVAL_CONTEXT_MODE}. "
            f"Pilihan yang sah: {list(VALID_CONTEXT_MODES)}"
        )

    return warnings
