"""Typed client for identity-service's published REST contract.

The only place identity-service's address is known. candidate-service never
reads identity-service's database; account and role facts are fetched per
request and never cached as canonical data.

Contract consumed: ``GET /auth/me`` with the caller's bearer token returns the
caller's account (``id``, ``role``, ...); 401 when the token is missing, invalid
or expired, or the account is not active.
"""

from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError

from app.services.session import Role, Session


class IdentityUnavailableError(Exception):
    """identity-service timed out, was unreachable or returned an unexpected response."""


class IdentityUnauthenticatedError(Exception):
    """identity-service rejected the presented credentials."""


class UnrecognizedRoleError(Exception):
    """identity-service returned a role outside the three recognized values."""


class _AccountRead(BaseModel):
    """The subset of identity-service's ``AccountRead`` this service consumes."""

    id: str
    role: str


class IdentityClient(Protocol):
    async def resolve_session(self, credentials: str) -> Session: ...


class HttpIdentityClient:
    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=timeout_seconds, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def resolve_session(self, credentials: str) -> Session:
        # Error messages are fixed strings: httpx errors embed the request URL,
        # which is an internal address that must never reach the frontend.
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
            account = _AccountRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise IdentityUnavailableError("identity-service returned an invalid body") from exc
        try:
            role = Role(account.role)
        except ValueError as exc:
            raise UnrecognizedRoleError("identity-service returned an unknown role") from exc
        return Session(account_identifier=account.id, role=role)
