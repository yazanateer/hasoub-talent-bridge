"""Searching Sentry for the run's invented values (infra-baseline 5.3; requirement 7.4).

Sentry's issue search matches a bare term against what it indexes of an issue: its title,
message and culprit. That is not every byte of an event, so a clean search is evidence, not
proof, that nothing personal reached Sentry; the scrubber (design: Monitoring) is what
removes bodies, query strings and headers.
"""

import os
from dataclasses import dataclass

import httpx


@dataclass
class Sentry:
    token: str
    org: str
    base_url: str = "https://sentry.io"

    def issues_matching(self, term: str, *, hours: int, client: httpx.Client | None = None) -> int:
        """How many issues of any project of the organisation match ``term``."""
        owned = client is None
        http = client or httpx.Client(timeout=30)
        try:
            response = http.get(
                f"{self.base_url}/api/0/organizations/{self.org}/issues/",
                params={"query": term, "statsPeriod": f"{hours}h", "project": "-1"},
                headers={"Authorization": f"Bearer {self.token}"},
            )
            if response.status_code != 200:
                raise AssertionError(
                    f"sentry: the issue search returned {response.status_code}, "
                    "expected 200 (CLOUD_SENTRY_TOKEN needs the event:read scope)"
                )
            data = response.json()
            return len(data) if isinstance(data, list) else 0
        finally:
            if owned:
                http.close()


def from_environment() -> Sentry | None:
    token = os.getenv("CLOUD_SENTRY_TOKEN", "").strip()
    org = os.getenv("CLOUD_SENTRY_ORG", "").strip()
    if not (token and org):
        return None
    return Sentry(token, org, os.getenv("CLOUD_SENTRY_URL", "https://sentry.io").rstrip("/"))
