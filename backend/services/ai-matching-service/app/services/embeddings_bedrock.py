"""BedrockEmbeddingClient: Cohere Embed Multilingual v3 on Bedrock (infra-baseline 2.6; 4.5).

The cloud Embedding_Client_Interface. Profiles and jobs are embedded as
``search_document``, a search question as ``search_query``, which is how this
model is meant to be used for retrieval across English, Arabic and Hebrew.
Every vector must have the stored width (``EMBEDDING_DIMENSION``, 1024 for this
model); any other width fails loudly instead of failing later on insert.

- At most ``BATCH_LIMIT`` texts per request (the model's limit); larger lists are
  split and the vectors returned in order.
- A text longer than the model takes is truncated at the end, as the local client
  reads whole texts; an empty text gets the zero vector without a request, as with
  the local client.

boto3 is imported in this module only (infra-baseline 1.5).
"""

import asyncio
import json
from typing import Any

import boto3
from botocore.config import Config

from app.services.embeddings import EmbeddingPurpose

# Cohere Embed v3 on Bedrock accepts at most 96 texts per request.
BATCH_LIMIT = 96
INPUT_TYPES: dict[EmbeddingPurpose, str] = {
    "document": "search_document",
    "query": "search_query",
}


class EmbeddingDimensionError(ValueError):
    """The model returned vectors of a width the stored columns cannot hold."""


class BedrockEmbeddingClient:
    def __init__(
        self,
        *,
        model: str,
        region: str,
        dimension: int,
        client: Any = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        missing = [
            setting
            for setting, value in (("BEDROCK_EMBEDDING_MODEL", model), ("CLOUD_REGION", region))
            if not value.strip()
        ]
        if missing:
            raise ValueError(
                f"EMBEDDING_CLIENT_KIND='bedrock' needs {', '.join(missing)}; "
                "set it in the environment"
            )
        self._model = model.strip()
        self._dimension = dimension
        self._client = client or boto3.client(
            "bedrock-runtime",
            region_name=region.strip(),
            config=Config(
                read_timeout=timeout_seconds, retries={"mode": "standard", "max_attempts": 3}
            ),
        )

    @property
    def dimension(self) -> int:
        return self._dimension

    async def embed(
        self, texts: list[str], *, purpose: EmbeddingPurpose = "document"
    ) -> list[list[float]]:
        vectors: list[list[float]] = [[0.0] * self._dimension for _ in texts]
        wanted = [index for index, text in enumerate(texts) if text.strip()]
        for start in range(0, len(wanted), BATCH_LIMIT):
            batch = wanted[start : start + BATCH_LIMIT]
            embedded = await self._request([texts[index] for index in batch], purpose)
            for index, vector in zip(batch, embedded, strict=True):
                vectors[index] = vector
        return vectors

    async def _request(self, texts: list[str], purpose: EmbeddingPurpose) -> list[list[float]]:
        body = json.dumps({"texts": texts, "input_type": INPUT_TYPES[purpose], "truncate": "END"})
        response = await asyncio.to_thread(
            self._client.invoke_model,
            modelId=self._model,
            body=body,
            contentType="application/json",
            accept="application/json",
        )
        payload = json.loads(response["body"].read())
        embeddings = payload.get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise ValueError("the embedding reply does not hold one vector per text")
        vectors = [[float(value) for value in vector] for vector in embeddings]
        for vector in vectors:
            if len(vector) != self._dimension:
                raise EmbeddingDimensionError(
                    f"the model returned {len(vector)}-dimensional vectors; the stored width "
                    f"is {self._dimension} (EMBEDDING_DIMENSION)"
                )
        return vectors
