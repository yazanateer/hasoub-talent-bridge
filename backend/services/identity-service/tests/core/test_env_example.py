from pathlib import Path

from app.core.config import DEV_JWT_SECRET, Settings

ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"
AUTH_PREFIXES = ("auth_", "seed_admin_")


def _env_example_entries() -> dict[str, str]:
    entries: dict[str, str] = {}
    for line in ENV_EXAMPLE.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        entries[key.strip()] = value.strip()
    return entries


def test_every_auth_setting_is_documented_in_env_example() -> None:
    entries = _env_example_entries()
    auth_settings = [name for name in Settings.model_fields if name.startswith(AUTH_PREFIXES)]
    assert auth_settings, "expected AUTH_*/SEED_ADMIN_* settings"
    missing = [name.upper() for name in auth_settings if name.upper() not in entries]
    assert missing == []


def test_env_example_commits_no_secret_values() -> None:
    entries = _env_example_entries()
    assert entries["AUTH_JWT_SECRET"].startswith("replace-with-")
    assert entries["AUTH_JWT_SECRET"] != DEV_JWT_SECRET
    assert entries["SEED_ADMIN_PASSWORD"].startswith("replace-with-")
    assert entries["SEED_ADMIN_EMAIL"].endswith("@example.com")


def test_auth_settings_have_local_defaults() -> None:
    settings = Settings(database_url="postgresql+asyncpg://x:x@localhost/x", _env_file=None)
    assert settings.auth_provider == "local"
    assert not any(name.startswith("aws") for name in Settings.model_fields)
