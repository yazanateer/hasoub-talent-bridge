# Feature: ui-integration-and-demo-readiness, Property 9: Demo guard refuses any non-dev environment
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from demo import guard
from demo.__main__ import main
from demo.client import Services
from demo.config import DEFAULT_URLS, SERVICES


@settings(max_examples=150, deadline=None)
@given(
    app_env=st.text(max_size=12).filter(lambda value: value != "dev"),
    service=st.sampled_from(SERVICES),
)
def test_any_non_dev_value_is_refused_with_its_name(
    tmp_path_factory: pytest.TempPathFactory, app_env: str, service: str
) -> None:
    root: Path = tmp_path_factory.mktemp("services")
    for name in SERVICES:
        (root / name).mkdir()
        value = app_env if name == service else "dev"
        (root / name / ".env").write_text(f"APP_ENV={value}\n")
    failures = guard.check(DEFAULT_URLS, {}, root)
    # A value with a newline is cut at the line end by the .env format.
    expected = app_env.splitlines()[0].strip().strip("\"'") if app_env.strip() else ""
    if expected == "dev":
        return
    assert [f.service for f in failures] == [service]
    assert "APP_ENV=dev" in failures[0].message


@settings(max_examples=100, deadline=None)
@given(app_env=st.text(min_size=1, max_size=12).filter(lambda v: v != "dev" and "\x00" not in v))
def test_the_commands_exit_non_zero_without_any_request(app_env: str) -> None:
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("APP_ENV", app_env)
        monkeypatch.setenv("DEMO_PASSWORD", "long-enough-password")

        def no_network(*_: object, **__: object) -> None:
            raise AssertionError("no request may be made")

        monkeypatch.setattr(Services, "__init__", no_network)
        for command in ("seed", "purge"):
            assert main([command]) == 2
