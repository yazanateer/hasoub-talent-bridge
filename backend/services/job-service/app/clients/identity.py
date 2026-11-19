"""Typed client for identity-service's published contracts.

The only place identity-service's address is known. job-service never reads
identity-service's database, and nothing fetched here is cached across requests
(referrers-and-jobs 6.4).

- ``GET /auth/me`` with the caller's bearer token: the caller's ``id`` and
  ``role``; 401 for a missing, invalid or expired token or a non-Active account.
- ``GET /internal/v1/referrers/{id}/standing`` with ``X-Internal-Api-Key``.
- ``POST /internal/v1/referrers/standings`` with ``X-Internal-Api-Key``.
- ``GET /internal/v1/hl-recipients`` with ``X-Internal-Api-Key``: every Active
  HL_Admin's ``account_id``, ``email`` and ``locale`` (threads 14.11).
- ``GET /internal/accounts/{id}/contact`` with ``X-Internal-Api-Key``: a Referrer's
  ``email`` and ``preferred_locale``, used for one notification and never stored
  (threads 19.7); 404 for an unknown or non-Active account.

Every error message is a fixed string: httpx errors embed the request URL, an
internal address that must never reach a response (6.7).
"""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.services.session import ApprovalState, ReferrerStanding, Role, Session

logger = logging.getLogger(__name__)

INTERNAL_KEY_HEADER = "X-Internal-Api-Key"


class IdentityUnavailableError(Exception):
    """identity-service timed out, was unreachable or returned an unexpected response."""


class IdentityUnauthenticatedError(Exception):
    """identity-service rejected the caller's credentials."""


class UnrecognizedRoleError(Exception):
    """identity-service returned a role outside the three recognized values."""


class ReferrerNotFoundError(Exception):
    """identity-service has no Referrer account with that id."""


SUPPORTED_LOCALES = ("en", "ar", "he")
DEFAULT_LOCALE = "en"


class AccountNotFoundError(Exception):
    """identity-service has no Active account with that id."""


@dataclass(frozen=True)
class Contact:
    """A recipient's address and Recipient_Locale; held only for one notification."""

    email: str
    locale: str  # one of en/ar/he


@dataclass(frozen=True)
class HlRecipient:
    account_id: uuid.UUID
    email: str
    locale: str


def _locale(value: str | None) -> str:
    return value if value in SUPPORTED_LOCALES else DEFAULT_LOCALE


class _ContactRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    email: str
    preferred_locale: str | None = None


class _HlRecipientRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    account_id: uuid.UUID
    email: str
    locale: str | None = None


class _HlRecipientsRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    recipients: list[_HlRecipientRead]


class _MeRead(BaseModel):
    """The subset of identity's ``AccountRead`` this service consumes."""

    model_config = ConfigDict(extra="ignore")

    id: uuid.UUID
    role: str


class _StandingRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    account_id: uuid.UUID
    role: str
    approval_state: ApprovalState | None
    full_name: str | None
    company_name: str | None

    def to_standing(self) -> ReferrerStanding:
        return ReferrerStanding(
            account_id=self.account_id,
            approval_state=self.approval_state,
            full_name=self.full_name,
            company_name=self.company_name,
        )


class _StandingBatchRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[_StandingRead]
    not_found: list[uuid.UUID]


def parse_role(value: str) -> Role:
    """Accept exactly the three recognized roles; anything else is UnrecognizedRoleError."""
    try:
        return Role(value)
    except ValueError as exc:
        raise UnrecognizedRoleError("identity-service returned an unknown role") from exc


class IdentityClient(Protocol):
    async def resolve_session(self, credentials: str) -> Session: ...

    async def get_standing(self, account_id: uuid.UUID) -> ReferrerStanding:
        """Raises ReferrerNotFoundError (404) or IdentityUnavailableError (anything else)."""
        ...

    async def get_standings(
        self, account_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, ReferrerStanding]: ...


class IdentityContactClient(Protocol):
    """The recipient lookups thread notifications need (threads 14.7)."""

    async def list_hl_recipients(self) -> list[HlRecipient]:
        """Every Active HL_Admin; raises IdentityUnavailableError on any failure."""
        ...

    async def get_contact(self, account_id: uuid.UUID) -> Contact:
        """Raises AccountNotFoundError (404) or IdentityUnavailableError (anything else)."""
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

    async def get_standing(self, account_id: uuid.UUID) -> ReferrerStanding:
        try:
            response = await self._http.get(
                f"/internal/v1/referrers/{account_id}/standing", headers=self._internal_headers()
            )
        except httpx.HTTPError as exc:
            raise IdentityUnavailableError("identity-service request failed") from exc
        if response.status_code == httpx.codes.NOT_FOUND:
            raise ReferrerNotFoundError("identity-service has no such referrer")
        self._check_internal_status(response)
        try:
            standing = _StandingRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise IdentityUnavailableError("identity-service returned an invalid body") from exc
        if standing.account_id != account_id or standing.role != Role.REFERRER.value:
            raise IdentityUnavailableError("identity-service returned an unexpected standing")
        return standing.to_standing()

    async def get_standings(
        self, account_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, ReferrerStanding]:
        unique = list(dict.fromkeys(account_ids))
        if not unique:
            return {}
        try:
            response = await self._http.post(
                "/internal/v1/referrers/standings",
                json={"account_ids": [str(i) for i in unique]},
                headers=self._internal_headers(),
            )
        except httpx.HTTPError as exc:
            raise IdentityUnavailableError("identity-service request failed") from exc
        self._check_internal_status(response)
        try:
            batch = _StandingBatchRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise IdentityUnavailableError("identity-service returned an invalid body") from exc
        return {item.account_id: item.to_standing() for item in batch.items}

    async def list_hl_recipients(self) -> list[HlRecipient]:
        try:
            response = await self._http.get(
                "/internal/v1/hl-recipients", headers=self._internal_headers()
            )
        except httpx.HTTPError as exc:
            raise IdentityUnavailableError("identity-service request failed") from exc
        self._check_internal_status(response)
        try:
            body = _HlRecipientsRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise IdentityUnavailableError("identity-service returned an invalid body") from exc
        return [
            HlRecipient(account_id=r.account_id, email=r.email, locale=_locale(r.locale))
            for r in body.recipients
        ]

    async def get_contact(self, account_id: uuid.UUID) -> Contact:
        try:
            response = await self._http.get(
                f"/internal/accounts/{account_id}/contact", headers=self._internal_headers()
            )
        except httpx.HTTPError as exc:
            raise IdentityUnavailableError("identity-service request failed") from exc
        if response.status_code == httpx.codes.NOT_FOUND:
            raise AccountNotFoundError("identity-service has no such active account")
        self._check_internal_status(response)
        try:
            contact = _ContactRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise IdentityUnavailableError("identity-service returned an invalid body") from exc
        return Contact(email=contact.email, locale=_locale(contact.preferred_locale))

    def _internal_headers(self) -> dict[str, str]:
        return {INTERNAL_KEY_HEADER: self._internal_api_key}

    @staticmethod
    def _check_internal_status(response: httpx.Response) -> None:
        if response.status_code == httpx.codes.UNAUTHORIZED:
            # The two services disagree on the key: a configuration error, surfaced
            # to callers as unavailable.
            logger.error("identity-service rejected IDENTITY_INTERNAL_API_KEY")
            raise IdentityUnavailableError("identity-service rejected the internal key")
        if response.status_code != httpx.codes.OK:
            raise IdentityUnavailableError("identity-service returned an unexpected status")
