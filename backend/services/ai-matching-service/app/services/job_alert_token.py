"""The Stop_Link token (job-alerts design "Stop_Link token"; requirements 4.2, 4.5).

``base64url(payload) + "." + base64url(HMAC-SHA256(secret, payload))`` with the
payload ``{"a": account_identifier, "p": "job-alert-stop", "e": expiry_unix}``.
The token names an account identifier only, never an email. Nothing is stored:
turning alerts off is idempotent, so a link may be followed any number of times
until it expires.

``verify_stop_token`` answers the account or ``None`` and never says why a token
failed, so the stop page can stay neutral (4.5). The signature is checked with
``hmac.compare_digest`` before the payload is parsed.
"""

import base64
import binascii
import hashlib
import hmac
import json
from datetime import datetime, timedelta
from typing import Any

PURPOSE = "job-alert-stop"
# A real token is under 200 characters. Longer input cannot be valid, so it is
# turned away before any decoding or hashing work.
MAX_TOKEN_LENGTH = 512
ACCOUNT_MAX_LENGTH = 64
_SIGNATURE_BYTES = hashlib.sha256().digest_size


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _decode(segment: str) -> bytes:
    """URL-safe base64 without padding; anything else raises ``ValueError``."""
    if not segment or not segment.isascii():
        raise ValueError("empty or non-ASCII segment")
    padded = segment + "=" * (-len(segment) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except binascii.Error as exc:
        raise ValueError("not base64url") from exc


def _signature(secret: str, payload: bytes) -> bytes:
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).digest()


def _require(secret: str, now: datetime) -> None:
    if not secret.strip():
        raise ValueError("a Stop_Link secret is required")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")


def sign_stop_token(account_identifier: str, *, secret: str, now: datetime, ttl_days: int) -> str:
    """A Stop_Link token for ``account_identifier``, valid for ``ttl_days`` from ``now``."""
    _require(secret, now)
    if not 0 < len(account_identifier) <= ACCOUNT_MAX_LENGTH:
        raise ValueError("account identifier must be 1 to 64 characters")
    if ttl_days < 1:
        raise ValueError("ttl_days must be at least 1")
    expiry = int((now + timedelta(days=ttl_days)).timestamp())
    payload = json.dumps(
        {"a": account_identifier, "p": PURPOSE, "e": expiry},
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return f"{_encode(payload)}.{_encode(_signature(secret, payload))}"


def verify_stop_token(token: object, *, secret: str, now: datetime) -> str | None:
    """The account a valid, unexpired Stop_Link names; ``None`` for anything else.

    Altered payload or signature, another key, another purpose, an expired link
    and anything that is not a token all give ``None``, with no reason (4.5).
    """
    _require(secret, now)
    if not isinstance(token, str) or len(token) > MAX_TOKEN_LENGTH or token.count(".") != 1:
        return None
    encoded_payload, encoded_signature = token.split(".")
    try:
        payload = _decode(encoded_payload)
        signature = _decode(encoded_signature)
    except ValueError:
        return None
    if len(signature) != _SIGNATURE_BYTES:
        return None
    if not hmac.compare_digest(signature, _signature(secret, payload)):
        return None
    claims = _claims(payload)
    if claims is None:
        return None
    account, expiry = claims
    if now.timestamp() >= expiry:
        return None
    return account


def _claims(payload: bytes) -> tuple[str, int] | None:
    """The account and expiry of a signed payload with exactly the expected shape."""
    try:
        data: Any = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or set(data) != {"a", "p", "e"}:
        return None
    account, purpose, expiry = data["a"], data["p"], data["e"]
    if purpose != PURPOSE:
        return None
    if not isinstance(account, str) or not 0 < len(account) <= ACCOUNT_MAX_LENGTH:
        return None
    # JSON true/false arrive as 1/0: a moment long past, so they fail as expired.
    if not isinstance(expiry, int):
        return None
    return account, expiry
