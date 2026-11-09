from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from app.services.object_storage import (
    LOCAL_FILE_ROUTE,
    InvalidFileSignature,
    LocalObjectStore,
    ObjectNotFound,
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


def _parts(url: str) -> tuple[str, int, str]:
    split = urlsplit(url)
    query = parse_qs(split.query)
    ref = split.path.removeprefix(LOCAL_FILE_ROUTE + "/")
    return ref, int(query["expires"][0]), query["signature"][0]


async def test_put_open_roundtrip_preserves_bytes(tmp_path: Path) -> None:
    store = LocalObjectStore(root=tmp_path, signing_key="k")
    ref = await store.put(key="cv/a/b", data=b"%PDF-1.7 data", content_type="application/pdf")
    assert await store.open(ref=ref) == b"%PDF-1.7 data"
    assert await store.content_type(ref=ref) == "application/pdf"


async def test_presigned_url_is_relative_and_expires_after_ttl(tmp_path: Path) -> None:
    clock = FakeClock()
    store = LocalObjectStore(root=tmp_path, signing_key="k", clock=clock)
    ref = await store.put(key="cv/a/b", data=b"x", content_type="application/pdf")
    url = await store.presigned_url(ref=ref, ttl_seconds=300)

    assert url.startswith(LOCAL_FILE_ROUTE + "/")
    assert str(tmp_path) not in url  # no internal storage location in the URL
    got_ref, expires, signature = _parts(url)
    assert expires == int(clock.now) + 300
    store.verify(ref=got_ref, expires=expires, signature=signature)

    clock.now += 301
    with pytest.raises(InvalidFileSignature):
        store.verify(ref=got_ref, expires=expires, signature=signature)


async def test_tampered_signature_or_ref_is_rejected(tmp_path: Path) -> None:
    store = LocalObjectStore(root=tmp_path, signing_key="k")
    ref = await store.put(key="cv/a/b", data=b"x", content_type="application/pdf")
    _, expires, signature = _parts(await store.presigned_url(ref=ref, ttl_seconds=60))
    with pytest.raises(InvalidFileSignature):
        store.verify(ref="cv/a/other", expires=expires, signature=signature)
    with pytest.raises(InvalidFileSignature):
        store.verify(ref=ref, expires=expires + 1000, signature=signature)


async def test_refs_cannot_escape_the_root(tmp_path: Path) -> None:
    store = LocalObjectStore(root=tmp_path / "store", signing_key="k")
    with pytest.raises(ObjectNotFound):
        await store.open(ref="../outside")


async def test_delete_is_idempotent_and_exists_tracks_it(tmp_path: Path) -> None:
    store = LocalObjectStore(root=tmp_path, signing_key="k")
    ref = await store.put(key="cv/r/v/original", data=b"%PDF-1", content_type="application/pdf")
    assert await store.exists(ref=ref) is True
    await store.delete(ref=ref)
    assert await store.exists(ref=ref) is False
    assert list(tmp_path.rglob("*.*")) == []  # the content-type sidecar is gone too
    await store.delete(ref=ref)  # a missing object is success (erasure, 13.9)
    assert await store.exists(ref="../outside") is False
