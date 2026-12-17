"""The single place where the product calls an AI model: Param 2 Embedding.

Every vector the product uses comes from `Embedder.embed`. Vectors are cached on disk by text,
so a text is only ever sent to the API once.
"""
import hashlib
import sqlite3
import threading
import time

import numpy as np
import requests

from . import config

BATCH_SIZE = 64


class EmbeddingError(RuntimeError):
    pass


def clean(text: str) -> str:
    return " ".join(text.split())[: config.MAX_TEXT_CHARS]


class Embedder:
    def __init__(self, cache_path=config.CACHE_PATH, offline=False):
        self.offline = offline
        self.lock = threading.Lock()
        self.db = sqlite3.connect(cache_path, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, vec BLOB)")
        self.api_calls = 0
        self.texts_sent = 0
        self.cache_hits = 0

    @staticmethod
    def _key(text, instruction):
        return hashlib.sha1(f"{config.MODEL}|{config.DIM}|{instruction or ''}|{text}".encode()).hexdigest()

    def embed(self, texts, instruction=None):
        """Returns one L2-normalised float32 row per text, shape (len(texts), DIM).

        `instruction` tells the model what the text will be compared for. Stored reference
        texts (the problem catalogue, the urgent signals) are embedded without one.
        """
        texts = [clean(t) for t in texts]
        out = np.zeros((len(texts), config.DIM), dtype=np.float32)
        missing = {}
        with self.lock:
            for i, text in enumerate(texts):
                row = self.db.execute("SELECT vec FROM cache WHERE key = ?", (self._key(text, instruction),)).fetchone()
                if row:
                    out[i] = np.frombuffer(row[0], dtype=np.float16)
                    self.cache_hits += 1
                else:
                    missing.setdefault(text, []).append(i)
            pending = list(missing)
            for start in range(0, len(pending), BATCH_SIZE):
                batch = pending[start:start + BATCH_SIZE]
                vecs = self._call_api(batch, instruction)
                for text, vec in zip(batch, vecs):
                    self.db.execute("INSERT OR REPLACE INTO cache VALUES (?, ?)",
                                    (self._key(text, instruction), vec.astype(np.float16).tobytes()))
                    out[missing[text]] = vec
                self.db.commit()
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.maximum(norms, 1e-9)

    def _call_api(self, batch, instruction):
        if self.offline:
            raise EmbeddingError("Text is not in the embedding cache and the embedder is offline.")
        if not config.API_URL or not config.API_KEY:
            raise EmbeddingError("Set BHARATGEN_API_URL and BHARATGEN_API_KEY in .env (see .env.example).")
        body = {"model": config.MODEL, "input": batch, "dimensions": config.DIM}
        if instruction:
            body["instruction"] = instruction
        last_error = None
        for attempt in range(4):
            try:
                # MODEL CALL: POST {BHARATGEN_API_URL}  model=param2-embedding, dimensions=1024
                response = requests.post(
                    config.API_URL,
                    headers={"Authorization": f"Bearer {config.API_KEY}"},
                    json=body,
                    timeout=120,
                )
                if response.status_code == 200:
                    data = sorted(response.json()["data"], key=lambda item: item["index"])
                    self.api_calls += 1
                    self.texts_sent += len(batch)
                    return [np.asarray(item["embedding"], dtype=np.float32) for item in data]
                last_error = f"HTTP {response.status_code}: {response.text[:200]}"
                if response.status_code in (400, 401, 403):
                    break
            except requests.RequestException as error:
                last_error = str(error)
            time.sleep(1.5 * (attempt + 1))
        raise EmbeddingError(f"Param 2 Embedding API call failed: {last_error}")

    def stats(self):
        return {"model": config.MODEL, "dimensions": config.DIM, "api_calls": self.api_calls,
                "texts_sent": self.texts_sent, "cache_hits": self.cache_hits}
