import uuid

import jwt
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.models.enums import Role
from app.services.auth_provider import InvalidTokenError, LocalAuthProvider
from tests.fakes import TEST_ACCESS_TTL, TEST_ISSUER, TEST_SECRET, FakeClock, make_provider

PROVIDER = make_provider()
passwords = st.text(min_size=1, max_size=120)


# Feature: auth-and-roles, Property 5: Passwords are stored non-reversibly and never exposed
@settings(max_examples=100, deadline=None)
@given(password=passwords, other=passwords)
def test_password_hash_is_non_reversible(password: str, other: str) -> None:
    hashed = PROVIDER.hash_password(password)
    assert hashed != password
    assert hashed.startswith("$bcrypt-sha256$")
    assert PROVIDER.verify_password(password, hashed)
    if other != password:
        assert not PROVIDER.verify_password(other, hashed)


def test_passwords_longer_than_bcrypt_limit_are_not_truncated() -> None:
    long = "a" * 100
    hashed = PROVIDER.hash_password(long)
    assert not PROVIDER.verify_password("a" * 99 + "b", hashed)


def test_verify_password_rejects_garbage_hash() -> None:
    assert not PROVIDER.verify_password("whatever", "not-a-hash")


# Feature: auth-and-roles, Property 6: Access-token issue/verify round-trip with
# configured lifetime and expiry
@settings(max_examples=100)
@given(account_id=st.uuids(), role=st.sampled_from(Role), elapsed=st.integers(0, 3 * 900))
def test_access_token_round_trip_and_expiry(
    account_id: uuid.UUID, role: Role, elapsed: int
) -> None:
    clock = FakeClock()
    provider = make_provider(clock)
    token = provider.issue_access_token(account_id=str(account_id), role=role)
    claims = provider.verify_access_token(token)
    assert claims.sub == str(account_id)
    assert claims.role == role
    assert claims.iss == TEST_ISSUER
    assert claims.exp == claims.iat + TEST_ACCESS_TTL

    clock.advance(elapsed)
    if elapsed < TEST_ACCESS_TTL:
        assert provider.verify_access_token(token).sub == str(account_id)
    else:
        with pytest.raises(InvalidTokenError):
            provider.verify_access_token(token)


def _encode(payload: dict[str, object], secret: str = TEST_SECRET) -> str:
    return jwt.encode(payload, secret, algorithm="HS256")


@pytest.mark.parametrize(
    "token",
    [
        "",
        "not-a-jwt",
        "a.b.c",
        _encode({"sub": "x", "role": "Candidate", "iss": TEST_ISSUER, "iat": 0}),  # no exp
        _encode({"sub": "x", "role": "Candidate", "iss": "someone-else", "iat": 0, "exp": 2**40}),
        _encode(
            {"sub": "x", "role": "Candidate", "iss": TEST_ISSUER, "iat": 0, "exp": 2**40},
            secret="a-different-secret-of-sufficient-length-000",
        ),
        _encode({"sub": "x", "role": "Root", "iss": TEST_ISSUER, "iat": 0, "exp": 2**40}),
    ],
    ids=["empty", "garbage", "three-parts", "no-exp", "bad-issuer", "bad-signature", "bad-role"],
)
def test_invalid_tokens_are_rejected(token: str) -> None:
    with pytest.raises(InvalidTokenError):
        PROVIDER.verify_access_token(token)


def test_alg_none_token_is_rejected() -> None:
    token = jwt.encode(
        {"sub": "x", "role": "HL_Admin", "iss": TEST_ISSUER, "iat": 0, "exp": 2**40},
        key="",
        algorithm="none",
    )
    with pytest.raises(InvalidTokenError):
        PROVIDER.verify_access_token(token)


# Feature: auth-and-roles, Property 20: Role-to-group mapping is a bijection stable
# under provider swap
@settings(max_examples=100)
@given(role=st.sampled_from(Role), suffix=st.text(min_size=1, max_size=8))
def test_role_group_round_trip_under_any_mapping(role: Role, suffix: str) -> None:
    assert PROVIDER.group_to_role(PROVIDER.role_to_group(role)) == role
    swapped = LocalAuthProvider(
        jwt_secret=TEST_SECRET,
        issuer=TEST_ISSUER,
        access_token_ttl_seconds=TEST_ACCESS_TTL,
        role_group_map={r: f"group-{r.value}-{suffix}" for r in Role},
    )
    assert swapped.group_to_role(swapped.role_to_group(role)) == role


def test_non_bijective_group_map_is_refused() -> None:
    with pytest.raises(ValueError):
        LocalAuthProvider(
            jwt_secret=TEST_SECRET,
            issuer=TEST_ISSUER,
            access_token_ttl_seconds=TEST_ACCESS_TTL,
            role_group_map={r: "same" for r in Role},
        )


def test_local_provider_opens_no_network_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("the local auth provider must not open network connections")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    provider = make_provider()
    hashed = provider.hash_password("correct horse battery staple")
    assert provider.verify_password("correct horse battery staple", hashed)
    token = provider.issue_access_token(account_id="acc", role=Role.CANDIDATE)
    assert provider.verify_access_token(token).sub == "acc"
