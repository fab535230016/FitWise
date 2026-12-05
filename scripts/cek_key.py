"""Cek tiap API key Gemini di .env: valid atau nggak, dan bisa akses model yang dipakai.

Cuma mengambil daftar model, jadi tidak memakai kuota generate.
Jalankan: python -m scripts.cek_key
"""

import json
import urllib.error
import urllib.request

from src.config import config

URL = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000"


def main() -> None:
    keys = config.GEMINI_API_KEYS
    target = [m for m in (config.GEMINI_MODEL, config.EVAL_JUDGE_MODEL) if m]
    print(f"Total key terbaca dari .env: {len(keys)}\n")
    for i, key in enumerate(keys, 1):
        label = f"key #{i} (...{key[-4:]})"
        req = urllib.request.Request(URL, headers={"x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                names = {m["name"].split("/")[-1] for m in json.load(r).get("models", [])}
            akses = "  ".join(f"{m}: {'OK' if m in names else 'TIDAK ADA'}" for m in target)
            print(f"{label}: VALID   {akses}")
        except urllib.error.HTTPError as e:
            try:
                status = json.loads(e.read()).get("error", {}).get("status", "")
            except ValueError:
                status = ""
            print(f"{label}: GAGAL (HTTP {e.code} {status}) -> cek lagi key ini")
        except Exception as e:
            print(f"{label}: gagal cek ({type(e).__name__}: {e})")


if __name__ == "__main__":
    main()
