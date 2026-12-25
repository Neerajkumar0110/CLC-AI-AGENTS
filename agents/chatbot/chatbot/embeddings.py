"""Gemini text embeddings with a persistent cache, for meaning-based search."""

import hashlib
import logging
import math

from google import genai
from google.genai import types

from chatbot.store import Store

logger = logging.getLogger(__name__)

DIMENSIONS = 768
BATCH = 50


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


def cosine(a: list[float], b: list[float]) -> float:
    # Vectors are stored normalized, so the dot product is the cosine similarity.
    return sum(x * y for x, y in zip(a, b))


class Embedder:
    """Wraps embed_content. `client` may be any object with a compatible
    `models.embed_content`, which keeps tests offline."""

    def __init__(self, model: str, store: Store, client=None, api_key: str | None = None) -> None:
        self.model = model
        self.store = store
        self._client = client
        self._api_key = api_key

    def _get_client(self):
        if self._client is None:
            self._client = genai.Client(api_key=self._api_key)
        return self._client

    def _embed(self, texts: list[str], task: str) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), BATCH):
            resp = self._get_client().models.embed_content(
                model=self.model,
                contents=texts[i:i + BATCH],
                config=types.EmbedContentConfig(task_type=task, output_dimensionality=DIMENSIONS),
            )
            out.extend(normalize(list(e.values)) for e in resp.embeddings)
        return out

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        hashes = [text_hash(t) for t in texts]
        cached = self.store.get_vectors(self.model, hashes)
        missing = [(h, t) for h, t in zip(hashes, texts) if h not in cached]
        if missing:
            fresh = self._embed([t for _, t in missing], "RETRIEVAL_DOCUMENT")
            new = {h: v for (h, _), v in zip(missing, fresh)}
            self.store.put_vectors(self.model, new)
            cached.update(new)
            logger.info("Embedded %d passages (%d from cache)", len(missing), len(texts) - len(missing))
        return [cached[h] for h in hashes]

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "RETRIEVAL_QUERY")[0]
