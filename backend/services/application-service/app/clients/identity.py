"""Typed client for identity-service's published contracts.

The only place identity-service's address is known. application-service never
reads identity-service's database, and nothing fetched here is stored (8.9).

- ``GET /auth/me`` with the caller's bearer token: the caller's ``id`` and
  ``role``; 401 for a missing, invalid or expired token or a non-Active account.
- ``GET /internal/v1/accounts/{id}/contact`` with ``X-Internal-Api-Key``: the
  email address and preferred locale of an Active account; 404 otherwise.

Every error message is a fixed string: httpx errors embed the request URL, an
internal address that must never reach a response or a log (13.14).
"""

import logging
import uuid
from dataclasses import dataclass, field
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.services.session import Role, Session

logger = logging.getLogger(__name__)

INTERNAL_KEY_HEADER = "X-Internal-Api-Key"


class IdentityUnavailableError(Exception):
    """identity-service timed out, was unreachable or returned an unexpected response."""


class IdentityUnauthenticatedError(Exception):
    """identity-service rejected the caller's credentials."""


class UnrecognizedRoleError(Exception):
    """identity-service returned a role outside the three recognized values."""


class ContactNotFoundError(Exception):
    """identity-service has no Active account with that id."""


@dataclass(frozen=True)
class Recipient:
    """Where a nudge goes. Held in memory only; never stored and never logged."""

    email: str = field(repr=False)
    locale: str | None


class _MeRead(BaseModel):
    """The subset of identity's ``AccountRead`` this service consumes."""

    model_config = ConfigDict(extra="ignore")

    id: uuid.UUID
    role: str


class _ContactRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    email: str
    preferred_locale: str | None = None


def parse_role(value: str) -> Role:
    """Accept exactly the three recognized roles; anything else is UnrecognizedRoleError."""
    try:
        return Role(value)
    except ValueError as exc:
        raise UnrecognizedRoleError("identity-service returned an unknown role") from exc


class IdentityClient(Protocol):
    async def resolve_session(self, credentials: str) -> Session: ...

    async def get_contact(self, account_id: uuid.UUID) -> Recipient:
        """Raises ContactNotFoundError (404) or IdentityUnavailableError (anything else)."""
        ...


class HttpIdentityClient:
    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float,
        internal_api_key: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=timeout_seconds, transport=transport
        )
        self._internal_api_key = internal_api_key

    async def aclose(self) -> None:
        await self._http.aclose()

    async def resolve_session(self, credentials: str) -> Session:
        try:
            response = await self._http.get(
                "/auth/me", headers={"Authorization": f"Bearer {credentials}"}
            )
        except httpx.HTTPError as exc:
            raise IdentityUnavailableError("identity-service request failed") from exc
        if response.status_code == httpx.codes.UNAUTHORIZED:
            raise IdentityUnauthenticatedError("identity-service rejected the credentials")
        if response.status_code != httpx.codes.OK:
            raise IdentityUnavailableError("identity-service returned an unexpected status")
        try:
            me = _MeRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise IdentityUnavailableError("identity-service returned an invalid body") from exc
        return Session(account_id=me.id, role=parse_role(me.role))

    async def get_contact(self, account_id: uuid.UUID) -> Recipient:
        try:
            response = await self._http.get(
                f"/internal/v1/accounts/{account_id}/contact",
                headers={INTERNAL_KEY_HEADER: self._internal_api_key},
            )
        except httpx.HTTPError as exc:
            raise IdentityUnavailableError("identity-service request failed") from exc
        if response.status_code == httpx.codes.NOT_FOUND:
            raise ContactNotFoundError("identity-service has no such active account")
        if response.status_code == httpx.codes.UNAUTHORIZED:
            # The two services disagree on the key: a configuration error, surfaced
            # to callers as unavailable.
            logger.error("identity-service rejected IDENTITY_INTERNAL_API_KEY")
            raise IdentityUnavailableError("identity-service rejected the internal key")
        if response.status_code != httpx.codes.OK:
            raise IdentityUnavailableError("identity-service returned an unexpected status")
        try:
            contact = _ContactRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise IdentityUnavailableError("identity-service returned an invalid body") from exc
        return Recipient(email=contact.email, locale=contact.preferred_locale)
