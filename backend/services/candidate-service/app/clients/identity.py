"""Typed client for identity-service's published REST contract.

The only place identity-service's address is known. candidate-service never
reads identity-service's database; account and role facts are fetched per
request and never cached as canonical data.

Contracts consumed, each with the caller's bearer token:

- ``GET /auth/me`` returns the caller's account (``id``, ``role``, ...); 401 when
  the token is missing, invalid or expired, or the account is not active.
- ``GET /accounts/{account_id}`` returns that account (``email``,
  ``preferred_locale``, ...); an admin may read any account, anyone else only
  their own (404 otherwise). Used to address transactional email.
"""

import logging
from dataclasses import dataclass
from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError

from app.services.session import Role, Session

logger = logging.getLogger(__name__)

SUPPORTED_LOCALES = ("en", "ar", "he")
DEFAULT_LOCALE = "en"


class IdentityUnavailableError(Exception):
    """identity-service timed out, was unreachable or returned an unexpected response."""


class IdentityUnauthenticatedError(Exception):
    """identity-service rejected the presented credentials."""


class UnrecognizedRoleError(Exception):
    """identity-service returned a role outside the three recognized values."""


class AccountNotFoundError(Exception):
    """identity-service has no account with that id visible to the caller."""


@dataclass(frozen=True)
class ResolvedRecipient:
    email: str
    locale: str  # one of en/ar/he; "en" when identity omits it or sends another value


class _AccountRead(BaseModel):
    """The subset of identity-service's ``AccountRead`` this service consumes."""

    id: str
    role: str


class _RecipientRead(BaseModel):
    """The subset of ``AccountRead`` used to address email; ``preferred_locale`` is optional."""

    email: str
    preferred_locale: str | None = None


class IdentityClient(Protocol):
    async def resolve_session(self, credentials: str) -> Session: ...

    async def get_recipient(self, credentials: str, account_id: str) -> ResolvedRecipient: ...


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

    async def get_recipient(self, credentials: str, account_id: str) -> ResolvedRecipient:
        try:
            response = await self._http.get(
                f"/accounts/{account_id}", headers={"Authorization": f"Bearer {credentials}"}
            )
        except httpx.HTTPError as exc:
            raise IdentityUnavailableError("identity-service request failed") from exc
        if response.status_code == httpx.codes.UNAUTHORIZED:
            raise IdentityUnauthenticatedError("identity-service rejected the credentials")
        if response.status_code in (
            httpx.codes.FORBIDDEN,
            httpx.codes.NOT_FOUND,
            httpx.codes.UNPROCESSABLE_ENTITY,
        ):
            raise AccountNotFoundError("identity-service has no such account for the caller")
        if response.status_code != httpx.codes.OK:
            raise IdentityUnavailableError("identity-service returned an unexpected status")
        try:
            account = _RecipientRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise IdentityUnavailableError("identity-service returned an invalid body") from exc
        locale = account.preferred_locale
        return ResolvedRecipient(
            email=account.email,
            locale=locale if locale in SUPPORTED_LOCALES else DEFAULT_LOCALE,
        )


class RecipientResolver(Protocol):
    async def resolve(self, account_id: str) -> ResolvedRecipient | None:
        """The recipient's address and locale, or None when it cannot be resolved."""
        ...


class IdentityRecipientResolver:
    """Resolves recipients with the acting user's credentials, bound per request."""

    def __init__(self, client: IdentityClient, credentials: str) -> None:
        self._client = client
        self._credentials = credentials

    async def resolve(self, account_id: str) -> ResolvedRecipient | None:
        try:
            recipient = await self._client.get_recipient(self._credentials, account_id)
        except (
            IdentityUnavailableError,
            IdentityUnauthenticatedError,
            AccountNotFoundError,
        ) as exc:
            logger.warning("recipient for account %s not resolved: %s", account_id, exc)
            return None
        return recipient if recipient.email else None
