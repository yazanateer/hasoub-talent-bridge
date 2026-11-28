"""Stop_Link token (job-alerts 2.3; requirements 4.2, 4.5)."""

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.services.job_alert_token import (
    MAX_TOKEN_LENGTH,
    PURPOSE,
    sign_stop_token,
    verify_stop_token,
)

SECRET = "test-stop-link-secret"
NOW = datetime(2026, 11, 28, 7, 0, tzinfo=UTC)
ACCOUNT = "acc-7f3a"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _forge(payload: Any, *, secret: str = SECRET, raw: bytes | None = None) -> str:
    """A token signed with ``secret`` over any payload: shape checks, not the signature."""
    body = raw if raw is not None else json.dumps(payload).encode("utf-8")
    return f"{_b64(body)}.{_b64(hmac.new(secret.encode(), body, hashlib.sha256).digest())}"


def _token(**overrides: Any) -> str:
    kwargs: dict[str, Any] = {"secret": SECRET, "now": NOW, "ttl_days": 90, **overrides}
    return sign_stop_token(ACCOUNT, **kwargs)


def _verify(token: object, now: datetime = NOW, secret: str = SECRET) -> str | None:
    return verify_stop_token(token, secret=secret, now=now)


def _expiry() -> int:
    return int((NOW + timedelta(days=90)).timestamp())


# --- round trip -------------------------------------------------------------------


def test_a_signed_token_names_its_account() -> None:
    assert _verify(_token()) == ACCOUNT


def test_the_token_is_url_safe_and_carries_the_account_only() -> None:
    token = _token()
    assert token.count(".") == 1 and "=" not in token
    assert all(c.isalnum() or c in "-_." for c in token)
    payload = json.loads(base64.urlsafe_b64decode(token.split(".")[0] + "=="))
    assert payload == {"a": ACCOUNT, "p": PURPOSE, "e": _expiry()}


def test_a_token_works_repeatedly_until_it_expires() -> None:
    token = _token()
    assert _verify(token) == _verify(token) == ACCOUNT
    last_second = NOW + timedelta(days=90) - timedelta(seconds=1)
    assert _verify(token, now=last_second) == ACCOUNT


def test_the_lifetime_follows_ttl_days() -> None:
    token = _token(ttl_days=1)
    assert _verify(token, now=NOW + timedelta(hours=23)) == ACCOUNT
    assert _verify(token, now=NOW + timedelta(days=1)) is None


# --- every way a token can be wrong (4.5) -------------------------------------------


def test_expired_at_the_expiry_second_and_after() -> None:
    token = _token()
    assert _verify(token, now=NOW + timedelta(days=90)) is None
    assert _verify(token, now=NOW + timedelta(days=400)) is None


def test_an_altered_payload_is_invalid() -> None:
    payload, signature = _token().split(".")
    other = _b64(
        json.dumps(
            {"a": "acc-someone-else", "p": PURPOSE, "e": _expiry()},
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
    )
    assert _verify(f"{other}.{signature}") is None
    # A later expiry under the original signature fails too.
    longer = _b64(
        json.dumps(
            {"a": ACCOUNT, "p": PURPOSE, "e": _expiry() + 86400},
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
    )
    assert _verify(f"{longer}.{signature}") is None


def test_an_altered_signature_is_invalid() -> None:
    payload, signature = _token().split(".")
    flipped = ("A" if signature[0] != "A" else "B") + signature[1:]
    assert _verify(f"{payload}.{flipped}") is None
    assert _verify(f"{payload}.{signature[:-2]}") is None


def test_another_secret_is_invalid() -> None:
    assert _verify(_token(secret="another-secret")) is None
    assert _verify(_token(), secret="another-secret") is None


@pytest.mark.parametrize("purpose", ["", "job-alert-start", "password-reset", None])
def test_a_wrong_purpose_is_invalid_even_when_signed(purpose: object) -> None:
    assert _verify(_forge({"a": ACCOUNT, "p": purpose, "e": _expiry()})) is None


@pytest.mark.parametrize(
    "payload",
    [
        {"a": ACCOUNT, "p": PURPOSE},  # no expiry
        {"a": ACCOUNT, "e": 9_999_999_999},  # no purpose
        {"p": PURPOSE, "e": 9_999_999_999},  # no account
        {"a": ACCOUNT, "p": PURPOSE, "e": 9_999_999_999, "x": 1},  # extra key
        {"a": "", "p": PURPOSE, "e": 9_999_999_999},
        {"a": "x" * 65, "p": PURPOSE, "e": 9_999_999_999},
        {"a": 42, "p": PURPOSE, "e": 9_999_999_999},
        {"a": ACCOUNT, "p": PURPOSE, "e": "9999999999"},
        {"a": ACCOUNT, "p": PURPOSE, "e": True},  # arrives as 1: long expired
        {"a": ACCOUNT, "p": PURPOSE, "e": 9_999_999_999.5},
        [ACCOUNT, PURPOSE, 9_999_999_999],
        "acc-7f3a",
        None,
    ],
)
def test_a_signed_payload_of_the_wrong_shape_is_invalid(payload: Any) -> None:
    assert _verify(_forge(payload)) is None


@pytest.mark.parametrize("raw", [b"not json", b"\xff\xfe", b""])
def test_a_signed_payload_that_is_not_json_is_invalid(raw: bytes) -> None:
    assert _verify(_forge(None, raw=raw)) is None


@pytest.mark.parametrize(
    "garbage",
    [
        "",
        ".",
        "..",
        "abc",
        "a.b.c",
        "abc.",
        ".abc",
        "!!!.???",
        "é.é",
        "a" * (MAX_TOKEN_LENGTH + 1),
        None,
        123,
        b"abc.def",
    ],
)
def test_garbage_is_invalid(garbage: object) -> None:
    assert _verify(garbage) is None


def test_a_too_long_token_is_refused_before_any_work() -> None:
    real = _token()
    assert _verify(real + "A" * (MAX_TOKEN_LENGTH - len(real) + 1)) is None


# --- misuse is a programming error, not an invalid link ------------------------------


@pytest.mark.parametrize("secret", ["", "   "])
def test_an_empty_secret_is_refused(secret: str) -> None:
    with pytest.raises(ValueError, match="secret"):
        sign_stop_token(ACCOUNT, secret=secret, now=NOW, ttl_days=90)
    with pytest.raises(ValueError, match="secret"):
        verify_stop_token(_token(), secret=secret, now=NOW)


def test_a_naive_time_is_refused() -> None:
    naive = datetime(2026, 11, 28, 7, 0)
    with pytest.raises(ValueError, match="timezone-aware"):
        sign_stop_token(ACCOUNT, secret=SECRET, now=naive, ttl_days=90)
    with pytest.raises(ValueError, match="timezone-aware"):
        verify_stop_token(_token(), secret=SECRET, now=naive)


@pytest.mark.parametrize("account", ["", "x" * 65])
def test_signing_needs_an_account_of_1_to_64_characters(account: str) -> None:
    with pytest.raises(ValueError, match="account"):
        sign_stop_token(account, secret=SECRET, now=NOW, ttl_days=90)


def test_signing_needs_a_positive_lifetime() -> None:
    with pytest.raises(ValueError, match="ttl_days"):
        sign_stop_token(ACCOUNT, secret=SECRET, now=NOW, ttl_days=0)
