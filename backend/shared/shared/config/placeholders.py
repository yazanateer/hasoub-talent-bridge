"""Refuse local example credentials outside development (infra-baseline 2.12; 5.5).

Each Service lists, for every Service_Credential it reads, the values that only ever
belong on a developer's machine: the value in its ``.env.example`` and its code
default. While ``APP_ENV`` is not ``dev``, a credential the Service uses that still
holds one of them stops start-up, and the message names the setting, never its value
(requirement 5.4). Each Service's tests read its ``.env.example`` with
``read_env_example`` and check that every example value is listed, so the two cannot
drift apart.

The secret store adds one more: the value Terraform writes into each SSM parameter
when it creates the name (infra-baseline 3.5), before a Platform_Maintainer writes
the real one. ``SECRET_STORE_PLACEHOLDER`` is refused for every credential outside
``dev``, listed or not, so a parameter nobody filled in stops start-up.
"""

from collections.abc import Collection, Mapping
from pathlib import Path

DEV_APP_ENV = "dev"

# Must equal the placeholder in infra/modules/secrets/main.tf (a test checks).
SECRET_STORE_PLACEHOLDER = "unset-written-by-terraform-set-the-real-value"


def placeholder_credential(
    app_env: str,
    in_use: Mapping[str, str | None],
    placeholders: Mapping[str, Collection[str]],
) -> str | None:
    """The first credential in ``in_use`` that still holds a local value, or ``None``.

    Always ``None`` while ``app_env`` is ``dev``. An unset (``None`` or empty) value is
    not a placeholder: whether a setting is required is each Service's own check.
    Every name in ``in_use`` must be listed in ``placeholders``. The secret store's
    ``SECRET_STORE_PLACEHOLDER`` counts as a local value for every name.
    """
    if app_env == DEV_APP_ENV:
        return None
    for name, value in in_use.items():
        local_values = placeholders[name]
        if value and (value in local_values or value == SECRET_STORE_PLACEHOLDER):
            return name
    return None


def placeholder_refusal(name: str) -> str:
    """The start-up error for ``name``; it never contains the value."""
    return (
        f"{name} still has its local example value; set the real value from the secret "
        f"store when APP_ENV is not '{DEV_APP_ENV}'"
    )


def read_env_example(path: Path) -> dict[str, str]:
    """``KEY=value`` pairs of an ``.env.example``, comments and blank lines skipped."""
    pairs: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        pairs[key.strip()] = value.strip()
    return pairs
