"""`.env.example` lists exactly the settings this service reads (ui-integration 12.1)."""

from pathlib import Path

from app.core.config import Settings

ENV_EXAMPLE = Path(__file__).resolve().parents[1] / ".env.example"


def _keys(path: Path) -> set[str]:
    keys: set[str] = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        keys.add(line.split("=", 1)[0].strip())
    return keys


def _settings_names() -> set[str]:
    names: set[str] = set()
    for name, field in Settings.model_fields.items():
        alias = field.validation_alias
        names.add((alias if isinstance(alias, str) else name).upper())
    return names


def test_env_example_lists_every_setting_and_nothing_else() -> None:
    listed = _keys(ENV_EXAMPLE)
    expected = _settings_names()
    assert listed - expected == set(), "keys in .env.example that no setting reads"
    assert expected - listed == set(), "settings missing from .env.example"


def test_every_key_has_a_comment_and_a_value() -> None:
    """Each key sits in a comment-led block and has a local value (12.1)."""
    lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    for index, raw in enumerate(lines):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        assert value.strip(), f"{key} has no value"
        block_start = index
        while block_start > 0 and lines[block_start - 1].strip():
            block_start -= 1
        block = lines[block_start:index]
        assert any(prior.strip().startswith("#") for prior in block), f"{key} has no comment"
