"""S3ObjectStore and the store contract both stores keep (infra-baseline 2.2; 4.3, 4.8, 4.9).

The contract cases run for ``local`` and ``s3``; S3 is mocked by moto, so no AWS
account or network is used.
"""

import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from moto import mock_aws

from app.core.config import Settings
from app.services.object_storage import (
    LocalObjectStore,
    ObjectNotFound,
    ObjectStore,
    build_object_store,
)
from app.services.object_storage_s3 import S3ObjectStore

REGION = "eu-central-1"
BUCKET = "hasoub-test-cv"
PDF = b"%PDF-1.7 Dana Levi, backend engineer"


@pytest.fixture
def aws() -> Iterator[None]:
    with mock_aws():
        boto3.client("s3", region_name=REGION).create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        yield


@pytest.fixture(params=["local", "s3"])
async def store(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[ObjectStore]:
    if request.param == "local":
        yield LocalObjectStore(root=tmp_path, signing_key="k")
        return
    with mock_aws():
        boto3.client("s3", region_name=REGION).create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        yield S3ObjectStore(bucket=BUCKET, region=REGION)


# --- the contract, for both stores ----------------------------------------------------


async def test_put_open_roundtrip_preserves_bytes(store: ObjectStore) -> None:
    ref = await store.put(key="cv/r/v/original", data=PDF, content_type="application/pdf")
    assert await store.open(ref=ref) == PDF


async def test_delete_is_idempotent_and_exists_tracks_it(store: ObjectStore) -> None:
    ref = await store.put(key="cv/r/v/original", data=PDF, content_type="application/pdf")
    assert await store.exists(ref=ref) is True
    await store.delete(ref=ref)
    assert await store.exists(ref=ref) is False
    await store.delete(ref=ref)  # a missing object is success (erasure, 13.9)


async def test_opening_a_missing_object_is_not_found(store: ObjectStore) -> None:
    with pytest.raises(ObjectNotFound):
        await store.open(ref="cv/none/none/original")


async def test_a_link_is_minted_for_a_stored_object(store: ObjectStore) -> None:
    ref = await store.put(key="cv/r/v/original", data=PDF, content_type="application/pdf")
    assert await store.presigned_url(ref=ref, ttl_seconds=300)


# --- S3 only --------------------------------------------------------------------------


@pytest.mark.usefixtures("aws")
async def test_objects_are_encrypted_and_keep_their_media_type() -> None:
    store = S3ObjectStore(bucket=BUCKET, region=REGION)
    await store.put(key="cv/r/v/original", data=PDF, content_type="application/pdf")

    head = boto3.client("s3", region_name=REGION).head_object(Bucket=BUCKET, Key="cv/r/v/original")

    assert head["ServerSideEncryption"] == "AES256"
    assert head["ContentType"] == "application/pdf"


@pytest.mark.usefixtures("aws")
async def test_the_download_link_is_signed_and_expires_after_the_ttl() -> None:
    store = S3ObjectStore(bucket=BUCKET, region=REGION)
    ref = await store.put(key="cv/r/v/original", data=PDF, content_type="application/pdf")

    url = await store.presigned_url(ref=ref, ttl_seconds=300)

    split = urlsplit(url)
    query = parse_qs(split.query)
    assert split.scheme == "https" and split.path.endswith("/cv/r/v/original")
    assert query["X-Amz-Expires"] == ["300"]
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert "X-Amz-Signature" in query


async def test_links_use_signature_version_4_in_every_region() -> None:
    """us-east-1 still defaults to the old SigV2 for presigned links; the store sets v4."""
    with mock_aws():
        store = S3ObjectStore(bucket=BUCKET, region="us-east-1")
        url = await store.presigned_url(ref="cv/r/v/original", ttl_seconds=60)
    assert parse_qs(urlsplit(url).query)["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]


def _stubbed(operation: str, code: str, status: int) -> tuple[S3ObjectStore, Stubber]:
    client = boto3.client(
        "s3", region_name=REGION, aws_access_key_id="x", aws_secret_access_key="x"
    )
    stubber = Stubber(client)
    stubber.add_client_error(operation, code, "refused", status)
    stubber.activate()
    return S3ObjectStore(bucket=BUCKET, region=REGION, client=client), stubber


async def test_a_refused_delete_raises() -> None:
    """4.9: a refusal reaches the erasure flow, which reports storage_delete_failed."""
    store, stubber = _stubbed("delete_object", "AccessDenied", 403)
    with pytest.raises(ClientError):
        await store.delete(ref="cv/r/v/original")
    stubber.deactivate()


async def test_a_refused_read_is_not_mistaken_for_a_missing_object() -> None:
    store, stubber = _stubbed("head_object", "403", 403)
    with pytest.raises(ClientError):
        await store.exists(ref="cv/r/v/original")
    stubber.deactivate()


@pytest.mark.parametrize(
    ("missing", "values"),
    [("OBJECT_STORE_BUCKET", {"bucket": " "}), ("CLOUD_REGION", {"region": ""})],
)
def test_a_missing_setting_fails_startup_naming_it(missing: str, values: dict[str, str]) -> None:
    with pytest.raises(ValueError, match=missing):
        S3ObjectStore(**({"bucket": BUCKET, "region": REGION} | values))


@pytest.mark.usefixtures("aws")
def test_the_factory_builds_s3_from_settings() -> None:
    settings = Settings(
        database_url="postgresql+asyncpg://x:x@localhost/x",
        object_store_kind="s3",
        object_store_bucket=BUCKET,
        cloud_region=REGION,
        _env_file=None,
    )
    assert isinstance(build_object_store(settings), S3ObjectStore)
    with pytest.raises(ValueError, match="OBJECT_STORE_BUCKET"):
        build_object_store(settings.model_copy(update={"object_store_bucket": ""}))


def test_the_local_store_never_loads_boto3() -> None:
    """4.10: selecting the local store imports no AWS code."""
    script = (
        "import sys\n"
        "from app.core.config import Settings\n"
        "from app.services.object_storage import build_object_store\n"
        "settings = Settings(database_url='postgresql+asyncpg://x:x@l/x', _env_file=None)\n"
        "build_object_store(settings)\n"
        "assert 'boto3' not in sys.modules and 'botocore' not in sys.modules, 'boto3 loaded'\n"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
