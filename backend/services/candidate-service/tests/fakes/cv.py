"""Fakes for the Object_Storage_Interface and the ai-matching-service client."""

import io
import uuid
import zipfile
from datetime import datetime

from app.clients.ai_matching import (
    AiMatchingUnavailableError,
    ErasureAck,
    ErasureRequest,
    ExtractedField,
    FieldProvenance,
    ParseAccepted,
    ParseRequest,
    StructuredExtraction,
)

PDF_BYTES = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


def docx_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<w:document/>")
    return buffer.getvalue()


class FakeObjectStore:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    async def put(self, *, key: str, data: bytes, content_type: str) -> str:
        self.objects[key] = (data, content_type)
        return key

    async def presigned_url(self, *, ref: str, ttl_seconds: int) -> str:
        return f"/cv-files/{ref}?ttl={ttl_seconds}&signature=fake"

    async def open(self, *, ref: str) -> bytes:
        return self.objects[ref][0]

    async def delete(self, *, ref: str) -> None:
        self.objects.pop(ref, None)

    async def exists(self, *, ref: str) -> bool:
        return ref in self.objects


class FakeAiMatching:
    def __init__(self, *, available: bool = True) -> None:
        self.available = available
        self.requests: list[ParseRequest] = []
        # C3 notifications received as (record_id, facts_version_id, occurred_at).
        self.confirmed: list[tuple[uuid.UUID, uuid.UUID, datetime]] = []
        # Lets a test fail only the notification while parsing stays available.
        self.notify_available = True
        self.fields = [
            ExtractedField(
                name="email",
                value="dana@example.com",
                confidence=0.95,
                provenance=FieldProvenance(start=0, end=16, text="dana@example.com"),
            ),
            ExtractedField(
                name="skills",
                value="Python",
                confidence=0.6,
                provenance=FieldProvenance(start=20, end=26, text="Python"),
            ),
        ]

    async def request_parse(self, req: ParseRequest) -> ParseAccepted:
        if not self.available:
            raise AiMatchingUnavailableError("ai-matching-service request failed")
        self.requests.append(req)
        return ParseAccepted(cv_version_id=req.cv_version_id, parse_status="Parsing")

    async def get_structured_extraction(self, cv_version_id: str) -> StructuredExtraction:
        if not self.available:
            raise AiMatchingUnavailableError("ai-matching-service request failed")
        return StructuredExtraction(cv_version_id=cv_version_id, fields=self.fields)

    async def notify_profile_confirmed(
        self, *, record_id: uuid.UUID, facts_version_id: uuid.UUID, occurred_at: datetime
    ) -> None:
        if not (self.available and self.notify_available):
            raise AiMatchingUnavailableError("ai-matching-service request failed")
        self.confirmed.append((record_id, facts_version_id, occurred_at))

    async def erase_artifacts(self, req: ErasureRequest) -> ErasureAck:
        if not self.available:
            raise AiMatchingUnavailableError("ai-matching-service request failed")
        return ErasureAck(erasure_id=req.erasure_id, erased_cv_version_ids=req.cv_version_ids)
