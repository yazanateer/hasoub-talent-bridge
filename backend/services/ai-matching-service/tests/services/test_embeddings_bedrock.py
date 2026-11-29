"""BedrockEmbeddingClient (infra-baseline 2.6; 4.5, 4.8): Cohere Embed v3 on Bedrock.

One test goes through botocore's Stubber, which checks the request against the
Bedrock API definition; the rest use a recording client so each request body can
be read. No network, no AWS account.
"""

import io
import json
import subprocess
import sys
from typing import Any

import boto3
import pytest
from botocore.response import StreamingBody
from botocore.stub import Stubber

from app.core.config import Settings
from app.services.embeddings import build_embedding_client
from app.services.embeddings_bedrock import (
    BATCH_LIMIT,
    BedrockEmbeddingClient,
    EmbeddingDimensionError,
)
from app.services.invocations import LoggedEmbeddingClient
from tests.services.test_invocations import MemorySink, Ticker

REGION = "eu-central-1"
MODEL = "cohere-embed-multilingual"
WIDTH = 1024


def body(vectors: list[list[float]]) -> dict[str, Any]:
    data = json.dumps({"embeddings": vectors, "id": "e-1"}).encode()
    return {"body": StreamingBody(io.BytesIO(data), len(data)), "contentType": "application/json"}


def vector(seed: float, width: int = WIDTH) -> list[float]:
    return [seed] * width


class Recording:
    """A Bedrock runtime client that answers each request with one vector per text,
    whose values are the text's position in the whole call (to check the order)."""

    def __init__(self, width: int = WIDTH) -> None:
        self.requests: list[dict[str, Any]] = []
        self.width = width

    def invoke_model(self, **kwargs: Any) -> dict[str, Any]:
        request = json.loads(kwargs["body"])
        self.requests.append({"modelId": kwargs["modelId"], **request})
        return body([vector(float(text.split()[-1]), self.width) for text in request["texts"]])


def client(recording: Any) -> BedrockEmbeddingClient:
    return BedrockEmbeddingClient(model=MODEL, region=REGION, dimension=WIDTH, client=recording)


async def test_a_stubbed_request_matches_the_bedrock_api() -> None:
    runtime = boto3.client(
        "bedrock-runtime", region_name=REGION, aws_access_key_id="x", aws_secret_access_key="x"
    )
    with Stubber(runtime) as stubber:
        stubber.add_response(
            "invoke_model",
            body([vector(0.1), vector(0.2)]),
            {
                "modelId": MODEL,
                "body": json.dumps(
                    {
                        "texts": ["Backend engineer, Python", "מפתחת Python"],
                        "input_type": "search_document",
                        "truncate": "END",
                    }
                ),
                "contentType": "application/json",
                "accept": "application/json",
            },
        )
        vectors = await client(runtime).embed(["Backend engineer, Python", "מפתחת Python"])
        stubber.assert_no_pending_responses()

    assert [len(v) for v in vectors] == [WIDTH, WIDTH]
    assert vectors[1][0] == 0.2


async def test_a_search_question_is_embedded_as_a_query() -> None:
    recording = Recording()
    logged = LoggedEmbeddingClient(client(recording), MemorySink(), Ticker())

    await logged.embed(["who knows python 1"], query="who knows python")
    await logged.embed(["profile text 1"], record_id="rec-1")

    assert [r["input_type"] for r in recording.requests] == ["search_query", "search_document"]


async def test_large_lists_are_split_at_the_model_limit_and_kept_in_order() -> None:
    recording = Recording()
    # Cohere Embed v3 on Bedrock takes at most 96 texts per request.
    assert BATCH_LIMIT == 96
    texts = [f"text {i}" for i in range(200)]

    vectors = await client(recording).embed(texts)

    assert [len(r["texts"]) for r in recording.requests] == [96, 96, 8]
    assert [v[0] for v in vectors] == [float(i) for i in range(len(texts))]


async def test_an_empty_text_gets_the_zero_vector_without_a_request() -> None:
    recording = Recording()

    vectors = await client(recording).embed(["", "text 1", "   "])

    assert [r["texts"] for r in recording.requests] == [["text 1"]]
    assert vectors[0] == [0.0] * WIDTH and vectors[2] == [0.0] * WIDTH
    assert vectors[1][0] == 1.0
    assert await client(Recording()).embed(["", " "]) == [[0.0] * WIDTH] * 2


async def test_a_vector_of_another_width_fails_loudly() -> None:
    with pytest.raises(EmbeddingDimensionError, match="384-dimensional.*1024"):
        await client(Recording(width=384)).embed(["text 1"])


async def test_a_reply_without_one_vector_per_text_is_an_error() -> None:
    class Short(Recording):
        def invoke_model(self, **kwargs: Any) -> dict[str, Any]:
            return body([vector(0.0)])

    with pytest.raises(ValueError, match="one vector per text"):
        await client(Short()).embed(["text 1", "text 2"])


@pytest.mark.parametrize(
    ("missing", "values"),
    [("BEDROCK_EMBEDDING_MODEL", {"model": ""}), ("CLOUD_REGION", {"region": " "})],
)
def test_a_missing_setting_fails_startup_naming_it(missing: str, values: dict[str, str]) -> None:
    arguments: dict[str, Any] = {"model": MODEL, "region": REGION, "dimension": WIDTH}
    arguments |= values
    with pytest.raises(ValueError, match=missing):
        BedrockEmbeddingClient(**arguments)


def test_the_factory_builds_bedrock_with_the_stored_width() -> None:
    settings = Settings(
        database_url="postgresql+asyncpg://x:x@localhost/x",
        embedding_client_kind="bedrock",
        bedrock_embedding_model=MODEL,
        cloud_region=REGION,
        _env_file=None,
    )
    built = build_embedding_client(settings)
    assert isinstance(built, BedrockEmbeddingClient) and built.dimension == WIDTH


def test_the_local_client_never_loads_boto3() -> None:
    """4.10: selecting the local embeddings imports no AWS code."""
    script = (
        "import sys\n"
        "from app.core.config import Settings\n"
        "from app.services.embeddings import build_embedding_client\n"
        "settings = Settings(database_url='postgresql+asyncpg://x:x@l/x', _env_file=None)\n"
        "build_embedding_client(settings)\n"
        "assert 'boto3' not in sys.modules and 'botocore' not in sys.modules, 'boto3 loaded'\n"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
