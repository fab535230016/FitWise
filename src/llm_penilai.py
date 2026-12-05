"""Model penilai (judge) LangChain untuk evaluasi, dengan rotasi API key.

Kalau di .env ada lebih dari satu key (GEMINI_API_KEY + GEMINI_API_KEYS),
penilai otomatis pindah ke key berikutnya saat key yang aktif kena limit (429).
Dengan satu key, perilakunya sama persis dengan ChatGoogleGenerativeAI biasa.
"""

from __future__ import annotations

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.outputs import ChatResult
from pydantic import PrivateAttr

from src.config import config
from src.generator import _api_keys, is_key_error, is_quota_error


class ChatGeminiRotasi(BaseChatModel):
    """Chat model yang meneruskan panggilan ke beberapa ChatGoogleGenerativeAI."""

    llms: list[Any]
    temperature: float = 0.0
    _aktif: int = PrivateAttr(default=0)
    _rusak: set = PrivateAttr(default_factory=set)

    @property
    def _llm_type(self) -> str:
        return "gemini-rotasi-key"

    def _urutan(self) -> list[int]:
        n = len(self.llms)
        return [(self._aktif + i) % n for i in range(n) if (self._aktif + i) % n not in self._rusak]

    def _pakai(self, idx: int):
        if idx != self._aktif:
            print(f"    [info] penilai pindah ke API key #{idx + 1} (key sebelumnya kena limit)")
            self._aktif = idx
        llm = self.llms[idx]
        llm.temperature = self.temperature  # ragas mengatur temperature lewat wrapper ini
        return llm

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        galat: Exception | None = None
        for idx in self._urutan():
            try:
                return self._pakai(idx)._generate(messages, stop=stop, run_manager=run_manager, **kwargs)
            except Exception as e:
                if is_key_error(e):
                    if idx not in self._rusak:
                        self._rusak.add(idx)
                        print(f"    [peringatan] API key #{idx + 1} ditolak Google (tidak valid), dilewati.")
                elif not is_quota_error(e):
                    raise
                galat = e
        if galat is None:
            raise RuntimeError("Semua API key penilai tidak valid, cek .env.")
        raise galat  # semua key kena limit: lempar galat terakhir apa adanya

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        galat: Exception | None = None
        for idx in self._urutan():
            try:
                return await self._pakai(idx)._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)
            except Exception as e:
                if is_key_error(e):
                    if idx not in self._rusak:
                        self._rusak.add(idx)
                        print(f"    [peringatan] API key #{idx + 1} ditolak Google (tidak valid), dilewati.")
                elif not is_quota_error(e):
                    raise
                galat = e
        if galat is None:
            raise RuntimeError("Semua API key penilai tidak valid, cek .env.")
        raise galat


def buat_llm_penilai(model: str | None = None, temperature: float = 0.0):
    """Bangun LLM penilai; model default = EVAL_JUDGE_MODEL (atau GEMINI_MODEL)."""
    from langchain_google_genai import ChatGoogleGenerativeAI

    model = model or config.EVAL_JUDGE_MODEL or config.GEMINI_MODEL
    keys = _api_keys()
    if not keys:
        raise RuntimeError("GEMINI_API_KEY belum diset -- isi dulu di .env sebelum jalanin evaluasi.")

    if len(keys) == 1:
        return ChatGoogleGenerativeAI(model=model, google_api_key=keys[0], temperature=temperature)

    # Retry internal dikecilkan supaya saat kena limit langsung pindah key,
    # bukan menunggu lama di key yang sama. Retry luar di skrip evaluasi tetap jalan.
    llms = [
        ChatGoogleGenerativeAI(model=model, google_api_key=k, temperature=temperature, max_retries=1)
        for k in keys
    ]
    return ChatGeminiRotasi(llms=llms, temperature=temperature)
