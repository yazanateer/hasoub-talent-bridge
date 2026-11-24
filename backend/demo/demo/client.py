"""Thin HTTP helpers over the services' public contracts."""

from typing import Any

import httpx

from demo.config import DemoConfig

Headers = dict[str, str]


class StepFailed(RuntimeError):
    """A demo step failed; the message names the service, the step and the fix."""


class Services:
    """One httpx client per service, keyed like ``DemoConfig.urls``."""

    def __init__(self, config: DemoConfig, transport: httpx.BaseTransport | None = None) -> None:
        self.config = config
        self.clients = {
            name: httpx.Client(base_url=url, timeout=20, transport=transport)
            for name, url in config.urls.items()
        }

    @property
    def identity(self) -> httpx.Client:
        return self.clients["identity-service"]

    @property
    def candidate(self) -> httpx.Client:
        return self.clients["candidate-service"]

    @property
    def job(self) -> httpx.Client:
        return self.clients["job-service"]

    @property
    def application(self) -> httpx.Client:
        return self.clients["application-service"]

    @property
    def ai(self) -> httpx.Client:
        return self.clients["ai-matching-service"]

    def close(self) -> None:
        for client in self.clients.values():
            client.close()


def expect(response: httpx.Response, step: str, *ok: int) -> Any:
    """The JSON body of an accepted response, else a StepFailed naming the step."""
    if response.status_code not in (ok or (200, 201)):
        service = response.request.url.host + ":" + str(response.request.url.port)
        raise StepFailed(
            f"{step} failed at {service} ({response.request.method} "
            f"{response.request.url.path} -> {response.status_code}): {response.text[:300]}"
        )
    if response.status_code == 204 or not response.content:
        return None
    return response.json()


def bearer(token: str) -> Headers:
    return {"Authorization": f"Bearer {token}"}
