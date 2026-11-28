"""Typed client for identity-service's published REST contract.

The only place identity-service's address is known. ai-matching-service never
reads identity-service's database; the caller's account and role are resolved
per request and never stored.

Contracts consumed:

- ``GET /auth/me``, with the caller's bearer token, returns the caller's account
  (``id``, ``role``, ...); 401 when the token is missing, invalid or expired, or
  the account is not active.
- ``GET /internal/accounts/{account_id}/contact`` with ``X-Internal-Api-Key``
  (job-alerts): ``{email, preferred_locale}`` of an Active account; 404 for an
  unknown or non-Active account. Used only to address a Job_Alert; the address
  is never stored or logged (NFR 2.2).
"""

from dataclasses import dataclass
from typing import Literal, Protocol
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ValidationError

from app.services.session import Role, Session

# Fixed error messages: httpx errors embed the request URL, which is an internal
# address that must never reach the frontend (NFR 1.3).
_FAILED = "identity-service request failed"
_REJECTED = "identity-service rejected the credentials"
_BAD_STATUS = "identity-service returned an unexpected status"
_BAD_BODY = "identity-service returned an invalid body"
_BAD_ROLE = "identity-service returned an unknown role"
_NOT_CONFIGURED = "identity-service internal key is not configured"


class IdentityUnavailableError(Exception):
    """identity-service timed out, was unreachable or returned an unexpected response."""


class IdentityUnauthenticatedError(Exception):
    """identity-service rejected the presented credentials."""


class UnrecognizedRoleError(Exception):
    """identity-service returned a role outside the three recognized values."""


@dataclass(frozen=True)
class Contact:
    """Where to send a Job_Alert, and in which language."""

    email: str
    locale: Literal["en", "ar", "he"]


class _ContactRead(BaseModel):
    email: str
    preferred_locale: Literal["en", "ar", "he"] = "en"


class _AccountRead(BaseModel):
    """The subset of identity-service's ``AccountRead`` this service consumes."""

    id: str
    role: str


class IdentityClient(Protocol):
    async def resolve_session(self, credentials: str) -> Session: ...

    async def get_contact(self, account_identifier: str) -> Contact | None:
        """None for an unknown or non-Active account; IdentityUnavailableError otherwise."""
        ...


class HttpIdentityClient:
    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float,
        internal_api_key: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._internal_key = internal_api_key
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=timeout_seconds, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def resolve_session(self, credentials: str) -> Session:
        try:
            response = await self._http.get(
                "/auth/me", headers={"Authorization": f"Bearer {credentials}"}
            )
        except httpx.HTTPError as exc:
            raise IdentityUnavailableError(_FAILED) from exc
        if response.status_code == httpx.codes.UNAUTHORIZED:
            raise IdentityUnauthenticatedError(_REJECTED)
        if response.status_code != httpx.codes.OK:
            raise IdentityUnavailableError(_BAD_STATUS)
        try:
            account = _AccountRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise IdentityUnavailableError(_BAD_BODY) from exc
        try:
            role = Role(account.role)
        except ValueError as exc:
            raise UnrecognizedRoleError(_BAD_ROLE) from exc
        return Session(account_identifier=account.id, role=role)

    async def get_contact(self, account_identifier: str) -> Contact | None:
        """The account's email and preferred locale, or None when it has none to give.

        404 (unknown or not Active) is None: that Candidate gets no email today.
        Anything else, a 401 for the key included, is IdentityUnavailableError.
        """
        if not (self._internal_key or "").strip():
            raise IdentityUnavailableError(_NOT_CONFIGURED)
        try:
            response = await self._http.get(
                f"/internal/accounts/{quote(account_identifier, safe='')}/contact",
                headers={"X-Internal-Api-Key": self._internal_key or ""},
            )
        except httpx.HTTPError as exc:
            raise IdentityUnavailableError(_FAILED) from exc
        if response.status_code == httpx.codes.NOT_FOUND:
            return None
        if response.status_code != httpx.codes.OK:
            raise IdentityUnavailableError(_BAD_STATUS)
        try:
            contact = _ContactRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise IdentityUnavailableError(_BAD_BODY) from exc
        return Contact(email=contact.email, locale=contact.preferred_locale)
