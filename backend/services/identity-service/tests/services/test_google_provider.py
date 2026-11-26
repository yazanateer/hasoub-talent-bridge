"""Google_Sign_In settings, provider selection and the fake provider (google-sign-in 1.1).

The shared contract test that the real Google provider must also pass is task 1.3.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from app.core.config import Settings
from app.services.auth_provider.google import (
    GOOGLE_SCOPES,
    GoogleConfigError,
    GoogleIdentity,
    GoogleRefused,
    build_google_provider,
    code_challenge,
    redirect_uri,
)
from app.services.auth_provider.google_fake import FakeGoogleProvider

ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"
NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)
CALLBACK = "http://localhost:5173/auth/google/callback"
VERIFIER = "v" * 64
PERSON = GoogleIdentity(
    subject="google-123", email="Lina@Example.org", email_verified=True, name="Lina"
)


def _settings(**overrides: object) -> Settings:
    return Settings(
        database_url="postgresql+asyncpg://x:x@localhost/x",
        _env_file=None,
        **overrides,  # type: ignore[arg-type]
    )


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def fake(clock: Clock) -> FakeGoogleProvider:
    return FakeGoogleProvider(
        secret="test-secret", authorize_url="http://localhost:5173/fake", clock=clock
    )


def _code(fake: FakeGoogleProvider, identity: GoogleIdentity = PERSON, **overrides: str) -> str:
    values = {
        "nonce": "nonce-1",
        "code_challenge": code_challenge(VERIFIER),
        "redirect_uri": CALLBACK,
    }
    values.update(overrides)
    return fake.mint_code(identity, **values)


async def _exchange(fake: FakeGoogleProvider, code: str, **overrides: str) -> GoogleIdentity:
    values = {"code_verifier": VERIFIER, "redirect_uri": CALLBACK, "nonce": "nonce-1"}
    values.update(overrides)
    return await fake.exchange(code=code, **values)


# --- settings and selection (9.1, 9.3, 9.5) ---------------------------------------


def test_google_sign_in_is_off_by_default() -> None:
    settings = _settings()

    assert settings.google_sign_in_enabled is False
    assert build_google_provider(settings) is None


def test_defaults_match_the_design() -> None:
    settings = _settings()

    assert settings.google_provider == "fake"
    assert settings.google_attempt_ttl_seconds == 600
    assert settings.google_http_timeout_seconds == 5.0
    assert settings.google_auto_link is True
    assert settings.google_admin_allowed is True
    assert redirect_uri(settings) == CALLBACK


def test_an_explicit_redirect_uri_wins() -> None:
    settings = _settings(google_redirect_uri="https://talent.example.org/auth/google/callback")

    assert redirect_uri(settings) == "https://talent.example.org/auth/google/callback"


def test_the_fake_provider_is_chosen_by_configuration() -> None:
    provider = build_google_provider(_settings(google_sign_in_enabled=True))

    assert isinstance(provider, FakeGoogleProvider)
    assert provider.name == "fake"


def test_the_fake_provider_is_refused_outside_dev() -> None:
    settings = _settings(google_sign_in_enabled=True, app_env="prod", auth_jwt_secret="s" * 40)

    with pytest.raises(GoogleConfigError, match="APP_ENV"):
        build_google_provider(settings)


@pytest.mark.parametrize(
    ("client_id", "secret", "missing"),
    [
        ("", "", "GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET"),
        ("id.apps.googleusercontent.com", " ", "GOOGLE_CLIENT_SECRET"),
        ("", "secret", "GOOGLE_CLIENT_ID"),
        ("replace-with-your-google-client-id", "secret", "GOOGLE_CLIENT_ID"),
    ],
)
def test_google_needs_a_client_id_and_secret(client_id: str, secret: str, missing: str) -> None:
    settings = _settings(
        google_sign_in_enabled=True,
        google_provider="google",
        google_client_id=client_id,
        google_client_secret=secret,
    )

    with pytest.raises(GoogleConfigError, match=missing):
        build_google_provider(settings)


@pytest.mark.parametrize("value", ["", "facebook", "googel"])
def test_an_unknown_provider_fails_naming_the_key(value: str) -> None:
    settings = _settings(google_sign_in_enabled=True, google_provider=value)

    with pytest.raises(GoogleConfigError, match="GOOGLE_PROVIDER"):
        build_google_provider(settings)


def test_the_client_secret_is_never_shown() -> None:
    settings = _settings(google_client_secret="very-secret-value")

    assert "very-secret-value" not in repr(settings)
    assert "very-secret-value" not in str(settings.model_dump())


def test_every_google_setting_is_documented_with_placeholders_for_secrets() -> None:
    entries = {}
    for line in ENV_EXAMPLE.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            key, _, value = line.partition("=")
            entries[key.strip()] = value.strip()
    google = [name.upper() for name in Settings.model_fields if name.startswith("google_")]

    assert [name for name in google if name not in entries] == []
    assert entries["GOOGLE_CLIENT_ID"].startswith("replace-with-")
    assert entries["GOOGLE_CLIENT_SECRET"].startswith("replace-with-")
    # The local demo value; the code default stays off (test above) and the fake
    # provider is refused outside APP_ENV=dev.
    assert entries["GOOGLE_SIGN_IN_ENABLED"] == "true"
    assert entries["GOOGLE_PROVIDER"] == "fake"


# --- the fake provider ------------------------------------------------------------


def test_pkce_challenge_is_s256() -> None:
    # RFC 7636, appendix B.
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"

    assert code_challenge(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_authorization_url_asks_for_the_identity_scopes_only(fake: FakeGoogleProvider) -> None:
    url = fake.authorization_url(
        state="state-1", nonce="nonce-1", code_challenge="cc", redirect_uri=CALLBACK
    )

    query = parse_qs(urlsplit(url).query)
    assert url.startswith("http://localhost:5173/fake?")
    assert query["scope"] == [" ".join(GOOGLE_SCOPES)]
    assert set(GOOGLE_SCOPES) == {"openid", "email", "profile"}
    assert query["state"] == ["state-1"]
    assert query["nonce"] == ["nonce-1"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["redirect_uri"] == [CALLBACK]


async def test_a_good_code_returns_the_identity(fake: FakeGoogleProvider) -> None:
    assert await _exchange(fake, _code(fake)) == PERSON


async def test_an_unverified_email_is_reported_as_unverified(fake: FakeGoogleProvider) -> None:
    unverified = GoogleIdentity(subject="g-2", email="x@example.org", email_verified=False)

    identity = await _exchange(fake, _code(fake, unverified))

    assert identity.email_verified is False


@pytest.mark.parametrize(
    "overrides",
    [
        {"code_verifier": "w" * 64},
        {"nonce": "nonce-2"},
        {"redirect_uri": "http://evil.example/auth/google/callback"},
    ],
    ids=["wrong-verifier", "wrong-nonce", "wrong-redirect"],
)
async def test_a_code_of_another_attempt_is_refused(
    fake: FakeGoogleProvider, overrides: dict[str, str]
) -> None:
    with pytest.raises(GoogleRefused):
        await _exchange(fake, _code(fake), **overrides)


async def test_an_expired_code_is_refused(fake: FakeGoogleProvider, clock: Clock) -> None:
    code = _code(fake)
    clock.now = NOW + timedelta(seconds=121)

    with pytest.raises(GoogleRefused):
        await _exchange(fake, code)


async def test_a_tampered_or_foreign_code_is_refused(fake: FakeGoogleProvider) -> None:
    other = FakeGoogleProvider(secret="other-secret", authorize_url="http://x/fake")
    head, payload, signature = _code(fake).split(".")

    for code in (_code(other), f"{head}.{payload}.{signature[::-1]}", "not-a-code"):
        with pytest.raises(GoogleRefused):
            await _exchange(fake, code)


def test_the_app_holds_no_provider_while_switched_off(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings
    from app.main import create_app

    # Independent of a developer's own .env, which may turn the demo value on.
    monkeypatch.setenv("GOOGLE_SIGN_IN_ENABLED", "false")
    get_settings.cache_clear()
    try:
        assert create_app().state.google_provider is None
    finally:
        get_settings.cache_clear()


def test_a_fake_code_is_never_an_access_token() -> None:
    from app.services.auth_provider import InvalidTokenError, LocalAuthProvider

    secret = "shared-service-secret"
    fake = FakeGoogleProvider(secret=secret, authorize_url="http://x/fake")
    local = LocalAuthProvider(
        jwt_secret=secret, issuer="identity-service", access_token_ttl_seconds=900
    )

    with pytest.raises(InvalidTokenError):
        local.verify_access_token(_code(fake))
