import ast
from pathlib import Path

import pytest

from app.core.config import DEV_JWT_SECRET, Settings
from app.main import create_app
from app.models.enums import Role
from app.services.auth_provider import (
    KNOWN_PROVIDERS,
    AuthProvider,
    AuthProviderConfigError,
    InvalidTokenError,
    LocalAuthProvider,
    build_auth_provider,
)

APP_DIR = Path(__file__).resolve().parents[2] / "app"
PROVIDER_PACKAGE = APP_DIR / "services" / "auth_provider"
PROVIDER_SDKS = {"jwt", "passlib", "bcrypt", "boto3", "botocore", "jose"}


def _settings(**overrides: object) -> Settings:
    return Settings(
        database_url="postgresql+asyncpg://x:x@localhost/x",
        _env_file=None,
        **overrides,  # type: ignore[arg-type]
    )


def test_local_is_the_default_provider() -> None:
    provider = build_auth_provider(_settings())
    assert isinstance(provider, LocalAuthProvider)
    assert provider.name == "local"


@pytest.mark.parametrize("value", ["", "  ", "cognito", "LDAP", "locall"])
def test_unknown_provider_fails_naming_the_key(value: str) -> None:
    with pytest.raises(AuthProviderConfigError, match="AUTH_PROVIDER"):
        build_auth_provider(_settings(auth_provider=value))


def test_service_fails_to_start_with_unknown_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
    monkeypatch.setenv("AUTH_PROVIDER", "nope")
    get_settings.cache_clear()
    try:
        with pytest.raises(AuthProviderConfigError, match="AUTH_PROVIDER"):
            create_app()
    finally:
        get_settings.cache_clear()


def test_dev_secret_is_refused_outside_dev() -> None:
    with pytest.raises(AuthProviderConfigError, match="AUTH_JWT_SECRET"):
        build_auth_provider(_settings(app_env="prod", auth_jwt_secret=DEV_JWT_SECRET))


def test_app_holds_exactly_one_provider_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
    get_settings.cache_clear()
    try:
        app = create_app()
    finally:
        get_settings.cache_clear()
    assert isinstance(app.state.auth_provider, LocalAuthProvider)


# Feature: auth-and-roles, Property 21: Provider implementations satisfy the same
# interface contract
@pytest.mark.parametrize("name", KNOWN_PROVIDERS)
async def test_every_known_provider_satisfies_the_contract(name: str) -> None:
    provider: AuthProvider = build_auth_provider(_settings(auth_provider=name))
    # infra-baseline 2.7: the credential contract speaks in users, not hashes.
    stored = await provider.create_user(
        account_id="acc-1",
        email="acc-1@example.org",
        password="correct horse battery staple",
        role=Role.CANDIDATE,
    )
    credential = {"account_id": "acc-1", "email": "acc-1@example.org", "stored": stored}
    assert await provider.check_password(password="correct horse battery staple", **credential)
    assert not await provider.check_password(password="wrong", **credential)
    for role in Role:
        token = provider.issue_access_token(account_id="acc-1", role=role)
        claims = provider.verify_access_token(token)
        assert (claims.sub, claims.role) == ("acc-1", role)
        assert provider.group_to_role(provider.role_to_group(role)) == role
    with pytest.raises(InvalidTokenError):
        provider.verify_access_token("garbage")


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def test_no_provider_sdk_is_imported_outside_the_provider_package() -> None:
    offenders = [
        str(path.relative_to(APP_DIR))
        for path in APP_DIR.rglob("*.py")
        if PROVIDER_PACKAGE not in path.parents and _imported_modules(path) & PROVIDER_SDKS
    ]
    assert offenders == []
