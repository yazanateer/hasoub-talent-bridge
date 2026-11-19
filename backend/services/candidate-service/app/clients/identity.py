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

Service-to-service, with the shared ``X-Internal-Api-Key`` instead of a user token
(one-on-one-scheduling):

- ``GET /internal/accounts/{account_id}/contact`` returns ``{email,
  preferred_locale}`` of an Active account; 401 for a missing or wrong key, 404
  for an unknown or non-Active account. Used where no caller token exists (the
  Reminder) and for every scheduling notification, and to address a Candidate's
  thread notification (threads 14.7).
- ``GET /internal/v1/hl-recipients`` returns ``{recipients: [{account_id, email,
  locale}]}``, every Active HL_Admin (threads 14.11); 401 for a missing or wrong
  key. Used to notify HL about a Candidate's thread message.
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


@dataclass(frozen=True)
class HlRecipient:
    """One Active HL_Admin: exactly the three fields of the HL recipients contract."""

    account_id: str
    email: str
    locale: str  # one of en/ar/he


class _HlRecipientRead(BaseModel):
    account_id: str
    email: str
    locale: str | None = None


class _HlRecipientsRead(BaseModel):
    recipients: list[_HlRecipientRead]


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


class IdentityContactClient(Protocol):
    async def get_contact(self, account_id: str) -> ResolvedRecipient:
        """Raises AccountNotFoundError (404) or IdentityUnavailableError (anything else)."""
        ...


class IdentityHlRecipientsClient(Protocol):
    async def list_hl_recipients(self) -> list[HlRecipient]:
        """Every Active HL_Admin; raises IdentityUnavailableError on any failure."""
        ...


class HttpIdentityClient:
    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float,
        internal_api_key: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=timeout_seconds, transport=transport
        )
        self._internal_api_key = internal_api_key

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

    async def get_contact(self, account_id: str) -> ResolvedRecipient:
        """Contact lookup without a user token, through the internal contract."""
        try:
            response = await self._http.get(
                f"/internal/accounts/{account_id}/contact",
                headers={"X-Internal-Api-Key": self._internal_api_key},
            )
        except httpx.HTTPError as exc:
            raise IdentityUnavailableError("identity-service request failed") from exc
        if response.status_code == httpx.codes.NOT_FOUND:
            raise AccountNotFoundError("identity-service has no such active account")
        if response.status_code == httpx.codes.UNAUTHORIZED:
            # Not a user error: the two services disagree on IDENTITY_INTERNAL_API_KEY.
            logger.error("identity-service rejected the internal API key; check configuration")
            raise IdentityUnavailableError("identity-service rejected the internal API key")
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

    async def list_hl_recipients(self) -> list[HlRecipient]:
        """The HL_Notification_Recipients, through the internal contract (threads 14.11)."""
        try:
            response = await self._http.get(
                "/internal/v1/hl-recipients",
                headers={"X-Internal-Api-Key": self._internal_api_key},
            )
        except httpx.HTTPError as exc:
            raise IdentityUnavailableError("identity-service request failed") from exc
        if response.status_code == httpx.codes.UNAUTHORIZED:
            logger.error("identity-service rejected the internal API key; check configuration")
            raise IdentityUnavailableError("identity-service rejected the internal API key")
        if response.status_code != httpx.codes.OK:
            raise IdentityUnavailableError("identity-service returned an unexpected status")
        try:
            body = _HlRecipientsRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise IdentityUnavailableError("identity-service returned an invalid body") from exc
        return [
            HlRecipient(
                account_id=item.account_id,
                email=item.email,
                locale=item.locale if item.locale in SUPPORTED_LOCALES else DEFAULT_LOCALE,
            )
            for item in body.recipients
        ]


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


class ServiceRecipientResolver:
    """Resolves recipients through the internal contact lookup; needs no caller token."""

    def __init__(self, client: IdentityContactClient) -> None:
        self._client = client

    async def resolve(self, account_id: str) -> ResolvedRecipient | None:
        try:
            recipient = await self._client.get_contact(account_id)
        except (IdentityUnavailableError, AccountNotFoundError) as exc:
            logger.warning("recipient for account %s not resolved: %s", account_id, exc)
            return None
        return recipient if recipient.email else None
