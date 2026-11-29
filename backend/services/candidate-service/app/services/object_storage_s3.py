"""S3ObjectStore: the cloud Object_Storage_Interface (infra-baseline 2.2; 4.3, 4.9).

Each CV version's Original_File is an object in one private bucket, encrypted at
rest. Uploads go through candidate-service as today (validated and scanned before
``put``), so only downloads use a link: a presigned GET that expires after the
same ``ttl_seconds`` the local store signs for. Nothing here is public.

Behaviour matches ``LocalObjectStore``:

- ``delete`` of a missing object is success (S3's own delete is idempotent);
- any refusal (access denied, missing bucket, network) raises, so the erasure
  flow reports ``storage_delete_failed`` and keeps the reference for a retry;
- ``open`` of a missing object raises ``ObjectNotFound``.

boto3 is imported in this module only (infra-baseline 1.5).
"""

import asyncio
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.services.object_storage import ObjectNotFound

_MISSING_CODES = frozenset({"NoSuchKey", "NotFound", "404"})


class S3ObjectStore:
    def __init__(self, *, bucket: str, region: str, client: Any = None) -> None:
        missing = [
            setting
            for setting, value in (("OBJECT_STORE_BUCKET", bucket), ("CLOUD_REGION", region))
            if not value.strip()
        ]
        if missing:
            raise ValueError(
                f"OBJECT_STORE_KIND='s3' needs {', '.join(missing)}; set it in the environment"
            )
        self._bucket = bucket.strip()
        self._client = client or boto3.client(
            "s3",
            region_name=region.strip(),
            # Presigned links must use Signature Version 4 in every region.
            config=Config(signature_version="s3v4", retries={"mode": "standard"}),
        )

    async def put(self, *, key: str, data: bytes, content_type: str) -> str:
        await asyncio.to_thread(
            self._client.put_object,
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            ServerSideEncryption="AES256",
        )
        return key

    async def presigned_url(self, *, ref: str, ttl_seconds: int) -> str:
        url: str = await asyncio.to_thread(
            self._client.generate_presigned_url,
            "get_object",
            Params={"Bucket": self._bucket, "Key": ref},
            ExpiresIn=ttl_seconds,
        )
        return url

    async def open(self, *, ref: str) -> bytes:
        def read() -> bytes:
            response = self._client.get_object(Bucket=self._bucket, Key=ref)
            body: bytes = response["Body"].read()
            return body

        try:
            return await asyncio.to_thread(read)
        except ClientError as exc:
            if _code(exc) in _MISSING_CODES:
                raise ObjectNotFound(ref) from exc
            raise

    async def delete(self, *, ref: str) -> None:
        # Raises on any refusal; a missing object is success (S3 answers 204).
        await asyncio.to_thread(self._client.delete_object, Bucket=self._bucket, Key=ref)

    async def exists(self, *, ref: str) -> bool:
        try:
            await asyncio.to_thread(self._client.head_object, Bucket=self._bucket, Key=ref)
        except ClientError as exc:
            if _code(exc) in _MISSING_CODES:
                return False
            raise
        return True


def _code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))
