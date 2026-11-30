"""The AuthProvider credential methods, local behaviour (infra-baseline 2.7).

``create_user``, ``check_password``, ``set_password`` and ``delete_user`` are the
seam a managed provider (Cognito, task 2.8) fills in. Locally they keep today's
bcrypt hashing exactly: the stored value is the hash, a missing password is
``UNUSABLE_PASSWORD``, and a check without a usable hash spends the same work.
"""

import socket
import typing
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.models.account import UNUSABLE_PASSWORD
from app.models.enums import Role
from app.services.auth_provider import AuthProvider, LocalAuthProvider
from tests.fakes import make_provider

PASSWORD = "correct horse battery staple"
passwords = st.text(min_size=1, max_size=72)


def _members(protocol: type) -> set[str]:
    return {
        name
        for name in vars(protocol)
        if not name.startswith("_") and callable(getattr(protocol, name, None))
    } | set(typing.get_type_hints(protocol))


def test_the_protocol_speaks_in_users_not_hashes() -> None:
    members = _members(AuthProvider)

    assert {"create_user", "check_password", "set_password", "delete_user"} <= members
    assert "hash_password" not in members
    assert "verify_password" not in members


def test_the_local_provider_satisfies_the_protocol() -> None:
    provider: AuthProvider = make_provider()  # mypy checks the structural match

    assert isinstance(provider, LocalAuthProvider)


async def test_create_user_stores_a_bcrypt_hash_of_the_password() -> None:
    provider = make_provider()

    stored = await provider.create_user(
        account_id="a1", email="a@example.org", password=PASSWORD, role=Role.CANDIDATE
    )

    assert stored.startswith("$bcrypt-sha256$")
    assert PASSWORD not in stored
    assert provider.verify_password(PASSWORD, stored)


async def test_create_user_without_a_password_stores_the_unusable_marker() -> None:
    stored = await make_provider().create_user(
        account_id="a1", email="a@example.org", password=None, role=Role.CANDIDATE
    )

    assert stored == UNUSABLE_PASSWORD


# Feature: infra-baseline, the local credential round trip matches today's hashing
@settings(max_examples=25, deadline=None)
@given(password=passwords, other=passwords)
async def test_check_password_accepts_only_the_stored_password(password: str, other: str) -> None:
    provider = make_provider()
    stored = await provider.create_user(
        account_id="a1", email="a@example.org", password=password, role=Role.REFERRER
    )

    assert await provider.check_password(
        account_id="a1", email="a@example.org", password=password, stored=stored
    )
    if other != password:
        assert not await provider.check_password(
            account_id="a1", email="a@example.org", password=other, stored=stored
        )


@pytest.mark.parametrize("stored", [None, UNUSABLE_PASSWORD], ids=["unknown", "no-password"])
async def test_a_check_without_a_usable_hash_is_false_after_a_real_hash_check(
    stored: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = make_provider()
    checked: list[str] = []
    verify = provider.verify_password

    def recording(plaintext: str, hashed: str) -> Any:
        checked.append(hashed)
        return verify(plaintext, hashed)

    monkeypatch.setattr(provider, "verify_password", recording)

    # Even the dummy's own password would not pass: the answer is always False.
    assert not await provider.check_password(
        account_id="", email="x@example.org", password=PASSWORD, stored=stored
    )

    # One verification against a real bcrypt hash, so the timing matches a wrong password.
    assert len(checked) == 1
    assert checked[0].startswith("$bcrypt-sha256$")


async def test_the_dummy_hash_is_made_once_per_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = make_provider()
    hashes: list[str] = []
    hash_password = provider.hash_password

    def recording(plaintext: str) -> str:
        hashed = hash_password(plaintext)
        hashes.append(hashed)
        return hashed

    monkeypatch.setattr(provider, "hash_password", recording)

    for _ in range(3):
        await provider.check_password(account_id="", email="x", password="p", stored=None)

    assert len(hashes) == 1


async def test_set_password_replaces_the_credential() -> None:
    provider = make_provider()
    old = await provider.create_user(
        account_id="a1", email="a@example.org", password=PASSWORD, role=Role.CANDIDATE
    )

    new = await provider.set_password(account_id="a1", email="a@example.org", password="n3w-pass")

    assert new != old
    assert provider.verify_password("n3w-pass", new)
    assert not provider.verify_password(PASSWORD, new)


async def test_set_password_to_none_leaves_no_usable_password() -> None:
    provider = make_provider()

    stored = await provider.set_password(account_id="a1", email="a@example.org", password=None)

    assert stored == UNUSABLE_PASSWORD
    assert not await provider.check_password(
        account_id="a1", email="a@example.org", password=PASSWORD, stored=stored
    )


async def test_delete_user_is_a_local_no_op() -> None:
    await make_provider().delete_user(account_id="a1")  # nothing to remove, nothing raised


async def test_the_credential_methods_open_no_network_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("the local auth provider must not open network connections")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    provider = make_provider()

    stored = await provider.create_user(
        account_id="a1", email="a@example.org", password=PASSWORD, role=Role.HL_ADMIN
    )
    await provider.check_password(
        account_id="a1", email="a@example.org", password=PASSWORD, stored=stored
    )
    await provider.set_password(account_id="a1", email="a@example.org", password=None)
    await provider.delete_user(account_id="a1")
