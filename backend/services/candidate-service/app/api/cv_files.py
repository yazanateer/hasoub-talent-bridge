"""Local presigned-style file endpoint for LocalObjectStore.

Unauthenticated by design: the signed, expiring URL is the capability, and
CvService mints one only after the ownership or HL_Admin check has passed
(cv-upload-and-parsing, Requirement 10.5). With OBJECT_STORE_KIND=s3 the URLs point
at S3 and this route is unused.
"""

from fastapi import APIRouter, Request, Response

from app.services.errors import Forbidden, NotFound
from app.services.object_storage import InvalidFileSignature, LocalObjectStore, ObjectNotFound

router = APIRouter()


@router.get("/{ref:path}", include_in_schema=False)
async def read_file(ref: str, expires: int, signature: str, request: Request) -> Response:
    store = request.app.state.object_store
    if not isinstance(store, LocalObjectStore):
        raise NotFound()
    try:
        store.verify(ref=ref, expires=expires, signature=signature)
        data = await store.open(ref=ref)
        content_type = await store.content_type(ref=ref)
    except InvalidFileSignature as exc:
        raise Forbidden("The file link is invalid or has expired.") from exc
    except ObjectNotFound as exc:
        raise NotFound() from exc
    return Response(content=data, media_type=content_type, headers={"Cache-Control": "no-store"})
