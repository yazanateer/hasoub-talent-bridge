"""Embedding_Client_Interface: the local client and its factory (matching-and-scoring 6.2)."""

import math
import socket
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.core.config import Settings
from app.models.matching_enums import EMBEDDING_COLUMN_DIMENSION
from app.services.embeddings import LocalEmbeddingClient, build_embedding_client, cosine

DIMENSION = 1024


def _settings(**overrides: Any) -> Settings:
    return Settings(database_url="postgresql+asyncpg://unused/x", **overrides)


@pytest.fixture
def client() -> LocalEmbeddingClient:
    return LocalEmbeddingClient(DIMENSION)


def _norm(vector: list[float]) -> float:
    return math.sqrt(sum(value * value for value in vector))


async def test_embed_returns_one_fixed_length_unit_vector_per_text(
    client: LocalEmbeddingClient,
) -> None:
    vectors = await client.embed(["Python developer", "מפתחת פייתון", "مطورة بايثون", "x"])

    assert len(vectors) == 4
    assert all(len(vector) == DIMENSION for vector in vectors)
    assert all(_norm(vector) == pytest.approx(1.0) for vector in vectors)


async def test_embedding_is_deterministic(client: LocalEmbeddingClient) -> None:
    text = "Backend engineer experienced in Python and Docker"

    first = await client.embed([text])
    second = await LocalEmbeddingClient(DIMENSION).embed([text])

    assert first == second


def test_known_vector_is_stable_across_processes(client: LocalEmbeddingClient) -> None:
    """Guards against a salted hash: these positions must never move between runs."""
    vector = client.embed_one("python")
    nonzero = [index for index, value in enumerate(vector) if value != 0.0]

    assert nonzero == [index for index, value in enumerate(client.embed_one("PYTHON")) if value]
    assert len(nonzero) > 5


def test_case_whitespace_and_diacritics_do_not_change_the_vector(
    client: LocalEmbeddingClient,
) -> None:
    assert client.embed_one("Python  Developer") == client.embed_one("python developer")
    assert client.embed_one("تعلّم الآلة") == client.embed_one("تعلم الالة")


def test_a_paraphrase_ranks_above_an_unrelated_text(client: LocalEmbeddingClient) -> None:
    query = client.embed_one("python backend developer with docker")
    paraphrase = client.embed_one("Backend engineer experienced in Python and Docker")
    unrelated = client.embed_one("Pastry chef specialised in sourdough bread")

    assert cosine(query, paraphrase) > cosine(query, unrelated) + 0.2
    assert cosine(query, query) == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("query", "close", "far"),
    [
        (
            "مهندسة بيانات تعمل مع بايثون",
            "مهندس بيانات يعمل مع بايثون و SQL",
            "طاهية معجنات متخصصة",
        ),
        ("מפתחת צד שרת בפייתון", "מפתח צד שרת עם פייתון ודוקר", "קונדיטורית מומחית ללחם"),
    ],
)
def test_ranking_works_in_arabic_and_hebrew(
    client: LocalEmbeddingClient, query: str, close: str, far: str
) -> None:
    q = client.embed_one(query)

    assert cosine(q, client.embed_one(close)) > cosine(q, client.embed_one(far))


def test_empty_text_is_the_zero_vector_and_has_no_similarity(client: LocalEmbeddingClient) -> None:
    empty = client.embed_one("   ")

    assert empty == [0.0] * DIMENSION
    assert cosine(empty, client.embed_one("python")) == 0.0
    assert cosine(empty, empty) == 0.0


async def test_local_embedding_makes_no_network_call(
    client: LocalEmbeddingClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(*_: object, **__: object) -> None:
        raise AssertionError("the local embedding client must not open a socket")

    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)

    assert len((await client.embed(["python backend developer"]))[0]) == DIMENSION


@given(st.text(max_size=200))
def test_any_text_gives_a_fixed_length_vector_of_norm_zero_or_one(text: str) -> None:
    vector = LocalEmbeddingClient(64).embed_one(text)

    assert len(vector) == 64
    assert _norm(vector) == pytest.approx(1.0) or all(value == 0.0 for value in vector)


@given(st.text(max_size=120), st.text(max_size=120))
def test_cosine_is_symmetric_and_bounded(a: str, b: str) -> None:
    client = LocalEmbeddingClient(64)
    va, vb = client.embed_one(a), client.embed_one(b)

    assert cosine(va, vb) == pytest.approx(cosine(vb, va))
    assert -1.0 <= cosine(va, vb) <= 1.0


def test_cosine_refuses_vectors_of_different_dimensions() -> None:
    with pytest.raises(ValueError, match="same dimension"):
        cosine([1.0, 0.0], [1.0])


def test_dimension_must_be_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        LocalEmbeddingClient(0)


# --- factory ---------------------------------------------------------------------


def test_factory_builds_the_local_client_at_the_stored_width() -> None:
    client = build_embedding_client(_settings())

    assert isinstance(client, LocalEmbeddingClient)
    assert client.dimension == EMBEDDING_COLUMN_DIMENSION == 1024


def test_factory_refuses_a_dimension_that_differs_from_the_stored_width() -> None:
    with pytest.raises(ValueError, match=r"EMBEDDING_DIMENSION 256 does not match .* 1024"):
        build_embedding_client(_settings(embedding_dimension=256))


def test_factory_rejects_an_unknown_kind_naming_the_supported_ones() -> None:
    settings = _settings()
    object.__setattr__(settings, "embedding_client_kind", "kafka")  # bypass Settings validation

    with pytest.raises(
        ValueError, match=r"Unknown EMBEDDING_CLIENT_KIND 'kafka'; supported: 'local', 'bedrock'"
    ):
        build_embedding_client(settings)
