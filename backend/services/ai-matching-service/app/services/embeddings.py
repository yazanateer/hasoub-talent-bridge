"""Embedding_Client_Interface and its local implementation (Requirement 8).

``EmbeddingClient`` is the narrow interface matching and search depend on.
``LocalEmbeddingClient`` is deterministic, offline and pure Python, so the whole
feature runs with no cloud account (8.2). ``BedrockEmbeddingClient``
(embeddings_bedrock.py, infra-baseline 2.6) is Cohere Embed Multilingual v3 on
Bedrock, EMBEDDING_CLIENT_KIND=bedrock, with no change to matching logic (8.3).

The local vectors are lexical, not semantic: hashed character n-grams and whole
words. They rank texts that share wording above unrelated ones, in any script.
Equivalence across languages is the SkillNormalizer's job, not this client's.
"""

import math
import zlib
from collections.abc import Sequence
from typing import Literal, Protocol

from app.core.config import EMBEDDING_CLIENT_KINDS, Settings
from app.models.matching_enums import EMBEDDING_COLUMN_DIMENSION
from app.services.skills import fold

_NGRAM_SIZES = (3, 4, 5)
# Whole words count more than the n-grams they contain.
_WORD_WEIGHT = 2.0
_SIGN_SALT = b"\x01"


# What a text is for: a stored document (a profile, a job) or a search question.
# Retrieval models embed the two differently; the local client treats them alike.
EmbeddingPurpose = Literal["document", "query"]


class EmbeddingClient(Protocol):
    async def embed(
        self, texts: list[str], *, purpose: EmbeddingPurpose = "document"
    ) -> list[list[float]]:
        """One vector per text, each of the configured dimension."""
        ...


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity in [-1, 1]; 0.0 when either vector is all zeros."""
    if len(a) != len(b):
        raise ValueError("cosine needs two vectors of the same dimension")
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def _features(text: str) -> list[tuple[str, float]]:
    folded = fold(text)
    if not folded:
        return []
    features = [(word, _WORD_WEIGHT) for word in folded.split(" ")]
    padded = f" {folded} "
    for size in _NGRAM_SIZES:
        features.extend(
            (padded[start : start + size], 1.0) for start in range(len(padded) - size + 1)
        )
    return features


class LocalEmbeddingClient:
    """Deterministic hashed n-gram vectors, L2-normalised, of a fixed dimension.

    The same text always gives the same vector, on any machine and in any process
    (``zlib.crc32`` rather than the salted built-in ``hash``). An empty text gives
    the zero vector.
    """

    def __init__(self, dimension: int) -> None:
        if dimension <= 0:
            raise ValueError("the embedding dimension must be positive")
        self._dimension = dimension

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self._dimension
        for feature, weight in _features(text):
            data = feature.encode("utf-8")
            bucket = zlib.crc32(data) % self._dimension
            sign = 1.0 if zlib.crc32(data + _SIGN_SALT) & 1 else -1.0
            vector[bucket] += sign * weight
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0.0:
            return vector
        return [value / norm for value in vector]

    async def embed(
        self, texts: list[str], *, purpose: EmbeddingPurpose = "document"
    ) -> list[list[float]]:
        # Lexical vectors are symmetric: a question and a document are embedded alike.
        return [self.embed_one(text) for text in texts]


def build_embedding_client(settings: Settings) -> EmbeddingClient:
    """Select the implementation named by EMBEDDING_CLIENT_KIND; unknown values fail startup.

    The vectors are stored in fixed-width pgvector columns, so a configured
    dimension that differs from the column width also fails startup instead of
    failing later on the first insert.
    """
    if settings.embedding_dimension != EMBEDDING_COLUMN_DIMENSION:
        raise ValueError(
            f"EMBEDDING_DIMENSION {settings.embedding_dimension} does not match the stored "
            f"vector width {EMBEDDING_COLUMN_DIMENSION}; changing it needs a migration"
        )
    if settings.embedding_client_kind == "local":
        return LocalEmbeddingClient(settings.embedding_dimension)
    if settings.embedding_client_kind == "bedrock":
        # Imported only when selected, so the local setup never loads boto3 (4.10).
        from app.services.embeddings_bedrock import BedrockEmbeddingClient

        return BedrockEmbeddingClient(
            model=settings.bedrock_embedding_model,
            region=settings.cloud_region,
            dimension=settings.embedding_dimension,
        )
    names = ", ".join(repr(kind) for kind in EMBEDDING_CLIENT_KINDS)
    raise ValueError(
        f"Unknown EMBEDDING_CLIENT_KIND {settings.embedding_client_kind!r}; supported: {names}"
    )
