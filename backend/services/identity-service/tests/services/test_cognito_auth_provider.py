"""CognitoAuthProvider against a moto user pool (infra-baseline 2.8; requirement 4.1).

Users land in their role's group, passwords are checked by the pool, identity stores
no hash, a reset changes the pool's password, a Google-only account has none, and
deleting the user removes it from the pool. Failures of the pool itself come from
``botocore.stub.Stubber``.
"""

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from botocore.exceptions import EndpointConnectionError
from botocore.stub import Stubber
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import UNUSABLE_PASSWORD
from app.models.enums import AccountState, Role
from app.services.auth import AuthService
from app.services.auth_provider import AuthProviderError
from app.services.auth_provider.cognito import POOL_CREDENTIAL, CognitoAuthProvider
from app.services.errors import InvalidCredentials
from tests.aws import REGION, Pool, cognito_pool
from tests.conftest import requires_db
from tests.fakes import FakeClock, RecordingNotifier, make_provider, make_settings

PASSWORD = "Correct-horse-battery-1"
NEW_PASSWORD = "Another-long-passphrase-2"
EMAIL = "cognito.user@example.org"


class Recording:
    """Passes every call to the real (moto) client and remembers it."""

    def __init__(self, client: Any) -> None:
        self.client = client
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __getattr__(self, operation: str) -> Callable[..., Any]:
        method = getattr(self.client, operation)

        def call(**params: Any) -> Any:
            self.calls.append((operation, params))
            return method(**params)

        return call

    def names(self) -> list[str]:
        return [operation for operation, _ in self.calls]


@pytest.fixture
def pool(monkeypatch: pytest.MonkeyPatch) -> Iterator[Pool]:
    with cognito_pool(monkeypatch) as created:
        yield created


def _provider(pool: Pool, client: Any = None) -> CognitoAuthProvider:
    return CognitoAuthProvider(
        user_pool_id=pool.pool_id,
        client_id=pool.client_id,
        region=REGION,
        tokens=make_provider(),
        client=client or pool.client,
    )


async def _user(provider: CognitoAuthProvider, password: str | None = PASSWORD) -> str:
    account_id = str(uuid.uuid4())
    await provider.create_user(
        account_id=account_id, email=EMAIL, password=password, role=Role.CANDIDATE
    )
    return account_id


async def _check(
    provider: CognitoAuthProvider, account_id: str, password: str, stored: str | None
) -> bool:
    return await provider.check_password(
        account_id=account_id, email=EMAIL, password=password, stored=stored
    )


# --- creating users ----------------------------------------------------------------


@pytest.mark.parametrize("role", list(Role))
async def test_a_new_user_lands_in_its_role_group_and_no_hash_is_stored(
    pool: Pool, role: Role
) -> None:
    provider = _provider(pool)
    account_id = str(uuid.uuid4())

    stored = await provider.create_user(
        account_id=account_id, email=EMAIL, password=PASSWORD, role=role
    )

    assert pool.groups_of(account_id) == [provider.role_to_group(role)] == [role.value]
    assert stored == POOL_CREDENTIAL
    assert PASSWORD not in stored and not stored.startswith("$")


async def test_the_pool_user_is_the_account_id_with_its_email_and_cognito_sends_nothing(
    pool: Pool,
) -> None:
    recording = Recording(pool.client)
    account_id = await _user(_provider(pool, recording))

    assert pool.attributes_of(account_id)["email"] == EMAIL
    assert pool.attributes_of(account_id)["email_verified"] == "true"
    create = dict(recording.calls)["admin_create_user"]
    assert create["Username"] == account_id
    assert create["MessageAction"] == "SUPPRESS"  # identity sends its own emails
    assert dict(recording.calls)["admin_set_user_password"]["Permanent"] is True


async def test_creating_the_same_user_again_carries_on(pool: Pool) -> None:
    provider = _provider(pool)
    account_id = await _user(provider, password=None)

    stored = await provider.create_user(
        account_id=account_id, email=EMAIL, password=PASSWORD, role=Role.REFERRER
    )

    assert stored == POOL_CREDENTIAL
    assert await _check(provider, account_id, PASSWORD, stored)
    assert Role.REFERRER.value in pool.groups_of(account_id)


# --- checking passwords --------------------------------------------------------------


async def test_sign_in_succeeds_and_fails_through_the_pool(pool: Pool) -> None:
    provider = _provider(pool)
    account_id = await _user(provider)

    assert await _check(provider, account_id, PASSWORD, POOL_CREDENTIAL)
    assert not await _check(provider, account_id, "Wrong-password-123", POOL_CREDENTIAL)
    assert not await _check(provider, str(uuid.uuid4()), PASSWORD, POOL_CREDENTIAL)


@pytest.mark.parametrize("stored", [None, UNUSABLE_PASSWORD], ids=["unknown", "no-password"])
async def test_a_check_without_a_usable_password_is_false_after_one_pool_call(
    pool: Pool, stored: str | None
) -> None:
    recording = Recording(pool.client)
    provider = _provider(pool, recording)
    account_id = await _user(provider)
    recording.calls.clear()

    # Even the right password: there is no usable credential to check it against.
    assert not await _check(provider, account_id, PASSWORD, stored)

    # One sign-in attempt, as a wrong password costs, never against this account.
    assert recording.names() == ["admin_initiate_auth"]
    assert recording.calls[0][1]["AuthParameters"]["USERNAME"] != account_id


# --- setting and clearing passwords ---------------------------------------------------


async def test_a_password_reset_changes_the_pool_password(pool: Pool) -> None:
    provider = _provider(pool)
    account_id = await _user(provider)

    stored = await provider.set_password(account_id=account_id, email=EMAIL, password=NEW_PASSWORD)

    assert stored == POOL_CREDENTIAL
    assert await _check(provider, account_id, NEW_PASSWORD, stored)
    assert not await _check(provider, account_id, PASSWORD, stored)


async def test_a_google_only_account_has_no_password_until_a_reset_adds_one(pool: Pool) -> None:
    provider = _provider(pool)
    account_id = str(uuid.uuid4())

    stored = await provider.create_user(
        account_id=account_id, email=EMAIL, password=None, role=Role.CANDIDATE
    )

    assert stored == UNUSABLE_PASSWORD
    assert pool.groups_of(account_id) == [Role.CANDIDATE.value]
    # Asking the pool directly: no password it was given works.
    assert not await _check(provider, account_id, PASSWORD, POOL_CREDENTIAL)

    added = await provider.set_password(account_id=account_id, email=EMAIL, password=PASSWORD)
    assert await _check(provider, account_id, PASSWORD, added)


async def test_clearing_a_password_leaves_none_that_works(pool: Pool) -> None:
    provider = _provider(pool)
    account_id = await _user(provider)

    stored = await provider.set_password(account_id=account_id, email=EMAIL, password=None)

    assert stored == UNUSABLE_PASSWORD
    assert not await _check(provider, account_id, PASSWORD, POOL_CREDENTIAL)


async def test_clearing_the_password_of_a_user_the_pool_lacks_is_fine(pool: Pool) -> None:
    stored = await _provider(pool).set_password(
        account_id=str(uuid.uuid4()), email=EMAIL, password=None
    )

    assert stored == UNUSABLE_PASSWORD


# --- deleting users ---------------------------------------------------------------------


async def test_deleting_the_user_removes_it_from_the_pool(pool: Pool) -> None:
    provider = _provider(pool)
    account_id = await _user(provider)

    await provider.delete_user(account_id=account_id)

    assert not pool.has_user(account_id)
    assert not await _check(provider, account_id, PASSWORD, POOL_CREDENTIAL)
    await provider.delete_user(account_id=account_id)  # already gone: nothing raised


# --- tokens stay identity's own -----------------------------------------------------------


async def test_access_tokens_are_identitys_own(pool: Pool) -> None:
    provider = _provider(pool)
    local = make_provider()

    token = provider.issue_access_token(account_id="acc-1", role=Role.HL_ADMIN)

    assert local.verify_access_token(token).sub == "acc-1"
    assert (
        provider.verify_access_token(
            local.issue_access_token(account_id="a", role=Role.CANDIDATE)
        ).role
        is Role.CANDIDATE
    )


# --- a pool that cannot answer ------------------------------------------------------------


def _stubbed(pool: Pool) -> tuple[CognitoAuthProvider, Stubber]:
    stubber = Stubber(pool.client)
    stubber.activate()
    return _provider(pool), stubber


async def test_throttling_is_an_error_not_a_wrong_password(pool: Pool) -> None:
    provider, stubber = _stubbed(pool)
    stubber.add_client_error(
        "admin_initiate_auth", "TooManyRequestsException", http_status_code=400
    )

    with pytest.raises(AuthProviderError) as raised:
        await _check(provider, "acc-1", PASSWORD, POOL_CREDENTIAL)

    assert raised.value.code == "TooManyRequestsException"
    assert PASSWORD not in str(raised.value) and EMAIL not in str(raised.value)
    stubber.assert_no_pending_responses()


async def test_the_timing_check_never_raises(pool: Pool) -> None:
    provider, stubber = _stubbed(pool)
    stubber.add_client_error("admin_initiate_auth", "InternalErrorException", http_status_code=500)

    assert not await _check(provider, "acc-1", PASSWORD, None)
    stubber.assert_no_pending_responses()


async def test_a_password_the_pool_policy_refuses_is_an_error(pool: Pool) -> None:
    provider, stubber = _stubbed(pool)
    stubber.add_response("admin_create_user", {"User": {"Username": "acc-1"}})
    stubber.add_response("admin_add_user_to_group", {})
    stubber.add_client_error("admin_set_user_password", "InvalidPasswordException")

    with pytest.raises(AuthProviderError) as raised:
        await provider.create_user(
            account_id="acc-1", email=EMAIL, password=PASSWORD, role=Role.CANDIDATE
        )

    assert raised.value.code == "InvalidPasswordException"
    assert PASSWORD not in str(raised.value) and EMAIL not in str(raised.value)


@pytest.mark.parametrize(
    ("operation", "call"),
    [
        ("admin_create_user", "create"),
        ("admin_add_user_to_group", "create"),
        ("admin_delete_user", "delete"),
        ("admin_set_user_password", "clear"),
    ],
)
async def test_other_pool_failures_are_errors(pool: Pool, operation: str, call: str) -> None:
    provider, stubber = _stubbed(pool)
    if operation == "admin_add_user_to_group":
        stubber.add_response("admin_create_user", {"User": {"Username": "acc-1"}})
    stubber.add_client_error(operation, "InternalErrorException", http_status_code=500)

    with pytest.raises(AuthProviderError) as raised:
        if call == "create":
            await provider.create_user(
                account_id="acc-1", email=EMAIL, password=None, role=Role.CANDIDATE
            )
        elif call == "delete":
            await provider.delete_user(account_id="acc-1")
        else:
            await provider.set_password(account_id="acc-1", email=EMAIL, password=None)

    assert raised.value.code == "InternalErrorException"


async def test_an_unreachable_pool_is_an_error(pool: Pool) -> None:
    class Unreachable:
        def __getattr__(self, operation: str) -> Callable[..., Any]:
            def call(**_: Any) -> Any:
                raise EndpointConnectionError(endpoint_url="https://cognito-idp.example")

            return call

    provider = _provider(pool, Unreachable())

    with pytest.raises(AuthProviderError) as raised:
        await _check(provider, "acc-1", PASSWORD, POOL_CREDENTIAL)

    assert raised.value.code == "EndpointConnectionError"


# --- the sign-in flow end to end, with the pool -------------------------------------------


@pytest.mark.integration
@requires_db
async def test_register_sign_in_and_reset_through_the_pool(db: AsyncSession, pool: Pool) -> None:
    clock = FakeClock()
    notifier = RecordingNotifier()
    provider = CognitoAuthProvider(
        user_pool_id=pool.pool_id,
        client_id=pool.client_id,
        region=REGION,
        tokens=make_provider(clock),
        client=pool.client,
    )
    auth = AuthService(db, provider, make_settings(), notifier, clock)

    account = await auth.register(email=EMAIL, password=PASSWORD, role=Role.REFERRER)
    await auth.verify_email(notifier.last_verification(EMAIL))

    assert account.hashed_password == POOL_CREDENTIAL  # no hash in identity's database
    assert account.account_state is AccountState.ACTIVE
    assert pool.groups_of(str(account.id)) == [Role.REFERRER.value]
    session = await auth.authenticate(email=EMAIL, password=PASSWORD)
    assert provider.verify_access_token(session.access_token).sub == str(account.id)
    with pytest.raises(InvalidCredentials):
        await auth.authenticate(email=EMAIL, password="Wrong-password-123")
    with pytest.raises(InvalidCredentials):
        await auth.authenticate(email="nobody@example.org", password=PASSWORD)

    await auth.request_password_reset(EMAIL)
    await auth.reset_password(token=notifier.last_reset(EMAIL), new_password=NEW_PASSWORD)

    assert (await auth.authenticate(email=EMAIL, password=NEW_PASSWORD)).account.id == account.id
    with pytest.raises(InvalidCredentials):
        await auth.authenticate(email=EMAIL, password=PASSWORD)
