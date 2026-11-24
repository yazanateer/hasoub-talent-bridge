"""Guard and preflight messages (12.9, 12.10)."""

from pathlib import Path

import httpx
import pytest

from demo import guard, preflight
from demo.__main__ import main
from demo.client import Services
from demo.config import DEFAULT_URLS, SERVICES, load_config


def _services_dir(tmp_path: Path, app_env: str | None = "dev") -> Path:
    for service in SERVICES:
        (tmp_path / service).mkdir()
        if app_env is not None:
            (tmp_path / service / ".env").write_text(f"APP_ENV={app_env}\n")
    return tmp_path


def test_guard_passes_for_local_dev(tmp_path: Path) -> None:
    assert guard.check(DEFAULT_URLS, {}, _services_dir(tmp_path)) == []


def test_guard_names_the_setting_and_required_value(tmp_path: Path) -> None:
    failures = guard.check(DEFAULT_URLS, {}, _services_dir(tmp_path, "prod"))
    assert len(failures) == len(SERVICES)
    assert all("APP_ENV is 'prod'" in f.message and "APP_ENV=dev" in f.message for f in failures)


def test_guard_refuses_a_remote_address(tmp_path: Path) -> None:
    urls = {**DEFAULT_URLS, "job-service": "https://jobs.example.org"}
    failures = guard.check(urls, {}, _services_dir(tmp_path))
    assert [f.service for f in failures] == ["job-service"]
    assert "not a loopback address" in failures[0].message


def test_process_environment_wins_over_service_files(tmp_path: Path) -> None:
    failures = guard.check(DEFAULT_URLS, {"APP_ENV": "staging"}, _services_dir(tmp_path))
    assert len(failures) == len(SERVICES)


def test_guard_requires_a_demo_password(tmp_path: Path) -> None:
    failures = guard.check(DEFAULT_URLS, {}, _services_dir(tmp_path), password="")
    assert [f.service for f in failures] == ["demo"]


def test_command_exits_2_and_sends_nothing_when_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("DEMO_PASSWORD", "long-enough-password")

    def no_network(*_: object, **__: object) -> None:
        raise AssertionError("no request may be made")

    monkeypatch.setattr(Services, "__init__", no_network)
    assert main(["seed"]) == 2
    assert "APP_ENV" in capsys.readouterr().err


def test_preflight_names_the_unreachable_service_and_the_fix() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.port == 8003:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200)

    config = load_config({"DEMO_PASSWORD": "x" * 12})
    services = Services(config, transport=httpx.MockTransport(handle))
    failures = preflight.check_health(services)
    assert [f.service for f in failures] == ["job-service"]
    assert "not reachable" in failures[0].message
    assert "backend/services/job-service" in failures[0].message


def test_preflight_reports_an_unmigrated_service() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.port == 8004:
            return httpx.Response(500, text="relation does not exist")
        return httpx.Response(200, json={})

    config = load_config({"DEMO_PASSWORD": "x" * 12})
    services = Services(config, transport=httpx.MockTransport(handle))
    failures = preflight.check_migrated(services, {"Authorization": "Bearer t"})
    assert [f.service for f in failures] == ["application-service"]
    assert "uv run alembic upgrade head" in failures[0].message
