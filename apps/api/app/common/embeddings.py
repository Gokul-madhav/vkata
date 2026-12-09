"""Embedding provider interface. OpenAI `POST /v1/embeddings` (text-embedding-3-small, 1536
dims) in every real environment; a deterministic bag-of-words fake for tests.

API facts used here were checked on 2026-11-29 against
https://developers.openai.com/api/reference/resources/embeddings/methods/create (ADR 0006):
up to 2048 inputs and 300k tokens per request, 8192 tokens per input, response
`data[].embedding` / `data[].index` / `usage.prompt_tokens`, 429 + Retry-After on rate limits.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.core.settings import ApiSettings

OPENAI_EMBEDDINGS_URL = "https://api.openai.com/v1/embeddings"
RETRY_STATUSES = {429, 500, 502, 503, 504}


class EmbeddingError(Exception):
    """Embedding failed. The message is safe to show to the user (no secrets, no content)."""


@dataclass(frozen=True)
class Embeddings:
    vectors: list[list[float]]
    model: str
    tokens: int


class EmbeddingProvider(Protocol):
    model: str
    dimensions: int

    async def embed(self, texts: Sequence[str]) -> Embeddings: ...


class OpenAIEmbeddings:
    def __init__(
        self,
        api_key: str,
        model: str,
        dimensions: int,
        *,
        batch_size: int = 128,
        timeout_s: float = 30.0,
        client: httpx.AsyncClient | None = None,
        max_attempts: int = 4,
    ) -> None:
        self._api_key = api_key
        self.model = model
        self.dimensions = dimensions
        self._batch = max(1, min(batch_size, 2048))
        self._client = client or httpx.AsyncClient(timeout=timeout_s)
        self._attempts = max_attempts

    async def embed(self, texts: Sequence[str]) -> Embeddings:
        if not self._api_key:
            raise EmbeddingError("OPENAI_API_KEY is not set, so documents can't be embedded")
        vectors: list[list[float]] = []
        tokens = 0
        for start in range(0, len(texts), self._batch):
            batch = list(texts[start : start + self._batch])
            data = await self._request(batch)
            rows = sorted(data["data"], key=lambda row: row["index"])
            if len(rows) != len(batch):
                raise EmbeddingError("embedding provider returned the wrong number of vectors")
            for row in rows:
                vec = [float(x) for x in row["embedding"]]
                if len(vec) != self.dimensions:
                    raise EmbeddingError(f"expected {self.dimensions} dimensions, got {len(vec)}")
                vectors.append(vec)
            tokens += int(data.get("usage", {}).get("prompt_tokens", 0))
        return Embeddings(vectors=vectors, model=self.model, tokens=tokens)

    async def _request(self, batch: list[str]) -> dict[str, Any]:
        body = {
            "model": self.model,
            "input": batch,
            "dimensions": self.dimensions,
            "encoding_format": "float",
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        delay = 1.0
        for attempt in range(1, self._attempts + 1):
            try:
                resp = await self._client.post(OPENAI_EMBEDDINGS_URL, json=body, headers=headers)
            except httpx.HTTPError as e:
                if attempt == self._attempts:
                    raise EmbeddingError(
                        f"embedding provider unreachable ({type(e).__name__})"
                    ) from e
            else:
                if resp.status_code == 200:
                    result: dict[str, Any] = resp.json()
                    return result
                if resp.status_code in (401, 403):
                    raise EmbeddingError("the embedding provider rejected the API key")
                if resp.status_code not in RETRY_STATUSES or attempt == self._attempts:
                    raise EmbeddingError(f"embedding provider error (HTTP {resp.status_code})")
                retry_after = resp.headers.get("retry-after")
                if retry_after and retry_after.replace(".", "", 1).isdigit():
                    delay = min(float(retry_after), 30.0)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30.0)
        raise EmbeddingError("embedding failed")  # unreachable


_WORD = re.compile(r"\w+", re.UNICODE)


class FakeEmbeddings:
    """Tests only. Hashed bag of words, L2-normalised: texts sharing words are close."""

    def __init__(self, dimensions: int, model: str = "fake-bow") -> None:
        self.model = model
        self.dimensions = dimensions
        self.calls = 0

    def vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dimensions
        for word in _WORD.findall(text.lower()):
            h = int.from_bytes(hashlib.sha256(word.encode()).digest()[:8], "big")
            vec[h % self.dimensions] += 1.0
        if not any(vec):
            vec[0] = 1.0  # cosine distance is undefined for the zero vector
        norm = math.sqrt(sum(x * x for x in vec))
        return [x / norm for x in vec]

    async def embed(self, texts: Sequence[str]) -> Embeddings:
        self.calls += 1
        vectors = [self.vector(t) for t in texts]
        return Embeddings(vectors, self.model, sum(len(t) // 4 for t in texts))


def create_embedder(settings: ApiSettings, dimensions: int) -> EmbeddingProvider:
    if settings.embedding_provider == "fake":
        return FakeEmbeddings(dimensions)
    return OpenAIEmbeddings(
        settings.openai_api_key.get_secret_value(),
        settings.embedding_model,
        dimensions,
        batch_size=settings.embedding_batch_size,
    )
