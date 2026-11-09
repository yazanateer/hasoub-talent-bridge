"""Attachment limits and validation, applied by the DeliveryEngine before any Send_Attempt.

Technical rules only: which media types a sender may carry and how large or many
attachments may be. Which file an owning service attaches, and why, is its own
business.
"""

from collections.abc import Sequence

from .messages import Attachment

# A later spec widens this set when it needs another media type.
ALLOWED_ATTACHMENT_MEDIA_TYPES = frozenset({"text/calendar"})
MAX_ATTACHMENTS = 3
MAX_ATTACHMENT_BYTES = 262_144
MAX_FILENAME_LENGTH = 100


def _safe_filename(name: str) -> bool:
    if not name or len(name) > MAX_FILENAME_LENGTH or name in (".", ".."):
        return False
    if "/" in name or "\\" in name:
        return False
    return not any(ord(char) < 0x20 or ord(char) == 0x7F for char in name)


def validate_attachments(attachments: Sequence[Attachment]) -> list[str]:
    """Every problem with ``attachments``; an empty list means they may be sent."""
    problems: list[str] = []
    if len(attachments) > MAX_ATTACHMENTS:
        problems.append(f"attachments: more than {MAX_ATTACHMENTS}")
    for index, attachment in enumerate(attachments):
        if attachment.media_type not in ALLOWED_ATTACHMENT_MEDIA_TYPES:
            problems.append(f"attachments[{index}].media_type")
        if not _safe_filename(attachment.filename):
            problems.append(f"attachments[{index}].filename")
        if len(attachment.content) > MAX_ATTACHMENT_BYTES:
            problems.append(f"attachments[{index}].content")
    return problems
