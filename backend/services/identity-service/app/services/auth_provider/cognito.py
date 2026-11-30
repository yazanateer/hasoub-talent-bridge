"""CognitoAuthProvider: the cloud Auth_Provider (infra-baseline 2.8; requirement 4.1).

Users, passwords and role groups live in one Cognito user pool; identity-service
stores no password hash. Access and refresh tokens stay identity's own (HS256,
``AUTH_JWT_SECRET``), so the SPA and the four other Services do not change: the
token and role-group methods are the local provider's, unchanged.

Pool operations, all on the account id as the pool username:

- ``create_user``: ``AdminCreateUser`` (email attribute, verified by identity's own
  flow, Cognito's invitation message suppressed), ``AdminAddUserToGroup`` with the
  role's group, then ``AdminSetUserPassword`` (permanent) when there is a password;
- ``check_password``: ``AdminInitiateAuth`` with ``ADMIN_USER_PASSWORD_AUTH``; the
  pool's tokens are discarded;
- ``set_password``: ``AdminSetUserPassword`` (permanent);
- ``delete_user``: ``AdminDeleteUser``.

What identity stores in ``Account.hashed_password`` is ``POOL_CREDENTIAL`` (a marker,
not a hash) or ``UNUSABLE_PASSWORD`` for an account with no password, as locally.
A wrong password, an unknown user or an unfinished pool user is ``False``; a pool
that cannot answer (throttling, outage, a password its policy refuses) raises
``AuthProviderError`` with the Cognito error code only, never the password or the
email. boto3 is imported in this module only (infra-baseline 1.5).
"""

import asyncio
import contextlib
import secrets
import uuid
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.models.account import UNUSABLE_PASSWORD
from app.models.enums import Role
from app.services.auth_provider.base import AuthProviderError, TokenClaims
from app.services.auth_provider.local import LocalAuthProvider

# Stored in Account.hashed_password for an account whose password the pool holds.
POOL_CREDENTIAL = "cognito-pool"

# A refused sign-in, not a failure of the pool.
_REFUSED_CODES = frozenset(
    {
        "NotAuthorizedException",
        "UserNotFoundException",
        "UserNotConfirmedException",
        "PasswordResetRequiredException",
    }
)


def _code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code") or "Unknown")


def _unusable_password() -> str:
    # Long and random, with every character class a pool policy may ask for.
    return f"{secrets.token_urlsafe(48)}aA1!"


class CognitoAuthProvider:
    name = "cognito"

    def __init__(
        self,
        *,
        user_pool_id: str,
        client_id: str,
        region: str,
        tokens: LocalAuthProvider,
        client: Any = None,
    ) -> None:
        self._pool = user_pool_id.strip()
        self._client_id = client_id.strip()
        self._tokens = tokens
        self._cognito = client or boto3.client(
            "cognito-idp",
            region_name=region.strip(),
            config=Config(retries={"mode": "standard", "max_attempts": 2}),
        )
        # A username no account ever has (account ids are UUIDs), asked about when
        # there is no usable password so the refusal costs one pool call too.
        self._timing_username = f"no-such-user-{uuid.uuid4().hex}"

    async def _call(self, operation: str, **params: Any) -> Any:
        method = getattr(self._cognito, operation)
        try:
            return await asyncio.to_thread(method, UserPoolId=self._pool, **params)
        except BotoCoreError as error:
            # Connection, timeout or endpoint problems: the pool did not answer.
            raise AuthProviderError(f"Cognito {operation}", type(error).__name__) from None

    def _failure(self, operation: str, error: ClientError) -> AuthProviderError:
        return AuthProviderError(f"Cognito {operation}", _code(error))

    async def _admin_auth(self, username: str, password: str) -> bool:
        try:
            reply = await self._call(
                "admin_initiate_auth",
                ClientId=self._client_id,
                AuthFlow="ADMIN_USER_PASSWORD_AUTH",
                AuthParameters={"USERNAME": username, "PASSWORD": password},
            )
        except ClientError as error:
            if _code(error) in _REFUSED_CODES:
                return False
            raise self._failure("admin_initiate_auth", error) from None
        # A challenge (for example a user created without a password) is not a sign-in.
        return "AuthenticationResult" in reply and not reply.get("ChallengeName")

    async def _set_pool_password(self, account_id: str, password: str) -> None:
        try:
            await self._call(
                "admin_set_user_password", Username=account_id, Password=password, Permanent=True
            )
        except ClientError as error:
            raise self._failure("admin_set_user_password", error) from None

    async def create_user(
        self, *, account_id: str, email: str, password: str | None, role: Role
    ) -> str:
        try:
            await self._call(
                "admin_create_user",
                Username=account_id,
                UserAttributes=[
                    {"Name": "email", "Value": email},
                    {"Name": "email_verified", "Value": "true"},
                ],
                MessageAction="SUPPRESS",
            )
        except ClientError as error:
            # A retry after the Account row failed to commit: carry on with that user.
            if _code(error) != "UsernameExistsException":
                raise self._failure("admin_create_user", error) from None
        try:
            await self._call(
                "admin_add_user_to_group",
                Username=account_id,
                GroupName=self._tokens.role_to_group(role),
            )
        except ClientError as error:
            raise self._failure("admin_add_user_to_group", error) from None
        if password is None:
            return UNUSABLE_PASSWORD
        await self._set_pool_password(account_id, password)
        return POOL_CREDENTIAL

    async def check_password(
        self, *, account_id: str, email: str, password: str, stored: str | None
    ) -> bool:
        if stored is None or stored == UNUSABLE_PASSWORD:
            # One pool call for an unknown or password-less Account too, so the
            # timing does not tell it from a wrong password. Its answer is ignored.
            with contextlib.suppress(AuthProviderError):
                await self._admin_auth(self._timing_username, password)
            return False
        return await self._admin_auth(account_id, password)

    async def set_password(self, *, account_id: str, email: str, password: str | None) -> str:
        if password is not None:
            await self._set_pool_password(account_id, password)
            return POOL_CREDENTIAL
        # No usable password: replace any pool password with one nobody knows.
        try:
            await self._set_pool_password(account_id, _unusable_password())
        except AuthProviderError as error:
            if error.code != "UserNotFoundException":
                raise
        return UNUSABLE_PASSWORD

    async def delete_user(self, *, account_id: str) -> None:
        try:
            await self._call("admin_delete_user", Username=account_id)
        except ClientError as error:
            if _code(error) != "UserNotFoundException":
                raise self._failure("admin_delete_user", error) from None

    # Tokens and role groups: identity's own, exactly as with the local provider.

    def issue_access_token(self, *, account_id: str, role: Role) -> str:
        return self._tokens.issue_access_token(account_id=account_id, role=role)

    def verify_access_token(self, token: str) -> TokenClaims:
        return self._tokens.verify_access_token(token)

    def role_to_group(self, role: Role) -> str:
        return self._tokens.role_to_group(role)

    def group_to_role(self, group: str) -> Role:
        return self._tokens.group_to_role(group)
