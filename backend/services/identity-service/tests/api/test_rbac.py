"""RBAC dependency behaviour with a fake provider and in-memory accounts (no database)."""

import uuid
from collections.abc import AsyncIterator

import jwt
import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from hypothesis import given, settings
from hypothesis import strategies as st

from app.api.deps import get_account_lookup, get_auth_provider, get_current_session, require_role
from app.api.errors import register_error_handlers
from app.models.account import Account
from app.models.enums import AccountState, Role
from app.services.session import Session
from tests.fakes import TEST_ACCESS_TTL, TEST_ISSUER, TEST_SECRET, FakeClock, make_provider

CLOCK = FakeClock()
PROVIDER = make_provider(CLOCK)
ACCOUNTS: dict[uuid.UUID, Account] = {}
RAN: list[str] = []

# Every non-empty subset of roles, each as one protected endpoint.
ROLE_SETS = [
    frozenset(r for i, r in enumerate(Role) if mask & (1 << i)) for mask in range(1, 2 ** len(Role))
]


def _path(roles: frozenset[Role]) -> str:
    return "/only/" + "-".join(sorted(r.value for r in roles))


async def _lookup(account_id: uuid.UUID) -> Account | None:
    return ACCOUNTS.get(account_id)


def _build_app() -> FastAPI:
    app = FastAPI()
    register_error_handlers(app)
    app.dependency_overrides[get_auth_provider] = lambda: PROVIDER
    app.dependency_overrides[get_account_lookup] = lambda: _lookup

    @app.get("/me")
    async def me(session: Session = Depends(get_current_session)) -> dict[str, str]:  # noqa: B008
        RAN.append("/me")
        return {"role": session.role.value}

    for roles in ROLE_SETS:
        path = _path(roles)

        async def endpoint(
            session: Session = Depends(require_role(*roles)),  # noqa: B008
            path: str = path,
        ) -> dict[str, str]:
            RAN.append(path)
            return {"role": session.role.value}

        app.add_api_route(path, endpoint, methods=["GET"])
    return app


APP = _build_app()


@pytest.fixture
async def api() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=APP), base_url="http://test") as client:
        yield client


def _account(role: Role, state: AccountState = AccountState.ACTIVE) -> Account:
    account = Account(
        id=uuid.uuid4(),
        email="x@hasoub.org",
        email_normalized="x@hasoub.org",
        hashed_password="-",
        role=role,
        account_state=state,
    )
    ACCOUNTS[account.id] = account
    return account


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _jwt(sub: str, *, iat: int, exp: int, iss: str = TEST_ISSUER, secret: str = TEST_SECRET) -> str:
    claims = {"sub": sub, "role": "HL_Admin", "iss": iss, "iat": iat, "exp": exp}
    return jwt.encode(claims, secret, algorithm="HS256")


def _issue(account_id: object) -> str:
    return PROVIDER.issue_access_token(account_id=str(account_id), role=Role.HL_ADMIN)


def _bad_tokens() -> dict[str, dict[str, str]]:
    admin = _account(Role.HL_ADMIN)
    disabled = _account(Role.HL_ADMIN, AccountState.DISABLED)
    unverified = _account(Role.HL_ADMIN, AccountState.UNVERIFIED)
    sub = str(admin.id)
    now = int(CLOCK().timestamp())
    return {
        "missing": {},
        "empty-bearer": {"Authorization": "Bearer "},
        "wrong-scheme": {"Authorization": f"Basic {_issue(admin.id)}"},
        "malformed": _bearer("not.a.jwt"),
        "expired": _bearer(_jwt(sub, iat=now - 2 * TEST_ACCESS_TTL, exp=now - TEST_ACCESS_TTL)),
        "bad-signature": _bearer(_jwt(sub, iat=now, exp=now + 60, secret="x" * 40)),
        "bad-issuer": _bearer(_jwt(sub, iat=now, exp=now + 60, iss="elsewhere")),
        "non-uuid-sub": _bearer(_issue("nope")),
        "missing-account": _bearer(_issue(uuid.uuid4())),
        "disabled-account": _bearer(_issue(disabled.id)),
        "unverified-account": _bearer(_issue(unverified.id)),
    }


BAD = _bad_tokens()


# Feature: auth-and-roles, Property 16: Authentication is evaluated before authorization
@settings(max_examples=100)
@given(kind=st.sampled_from(sorted(BAD)), roles=st.sampled_from(ROLE_SETS + [None]))
async def test_unauthenticated_requests_get_401_never_403(
    kind: str, roles: frozenset[Role] | None
) -> None:
    path = "/me" if roles is None else _path(roles)
    RAN.clear()
    async with AsyncClient(transport=ASGITransport(app=APP), base_url="http://test") as client:
        response = await client.get(path, headers=BAD[kind])
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "unauthenticated"
    assert RAN == []


# Feature: auth-and-roles, Property 17: RBAC allows a request iff the session role is
# permitted
@settings(max_examples=100)
@given(role=st.sampled_from(Role), roles=st.sampled_from(ROLE_SETS))
async def test_rbac_allows_iff_role_permitted(role: Role, roles: frozenset[Role]) -> None:
    account = _account(role)
    token = PROVIDER.issue_access_token(account_id=str(account.id), role=role)
    RAN.clear()
    async with AsyncClient(transport=ASGITransport(app=APP), base_url="http://test") as client:
        response = await client.get(_path(roles), headers=_bearer(token))
    if role in roles:
        assert response.status_code == 200
        assert response.json() == {"role": role.value}
        assert [_path(roles)] == RAN
    else:
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"
        assert RAN == []


async def test_role_comes_from_the_account_not_the_token(api: AsyncClient) -> None:
    account = _account(Role.CANDIDATE)
    stale = PROVIDER.issue_access_token(account_id=str(account.id), role=Role.HL_ADMIN)
    response = await api.get(_path(frozenset({Role.HL_ADMIN})), headers=_bearer(stale))
    assert response.status_code == 403
