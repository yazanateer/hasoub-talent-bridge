"""Which credentials the cloud Environment provisions for a Service, for tests.

A credential a Service checks but ``infra/modules/secrets`` does not create keeps its
local example value in the cloud, and the Service refuses to start there
(``shared.config.placeholders``). Each Service's tests compare the two.
"""

import re
from pathlib import Path


def provisioned_credentials(secrets_module: Path, service: str) -> set[str]:
    """The environment variables the module's ``main.tf`` gives ``service``.

    ``service`` is the module's short name (``job``, not ``job-service``). The names are
    its own parameters and the shared keys it reads.
    """
    text = secrets_module.read_text(encoding="utf-8")
    own = re.search(rf"(?m)^    {re.escape(service)}\s*= \[(.*?)\]", text)
    shared = re.search(rf"(?ms)^    {re.escape(service)} = \{{\n(.*?)^    \}}", text)
    if own is None or shared is None:
        raise ValueError(f"no credentials listed for {service!r} in {secrets_module}")
    return set(re.findall(r'"([A-Z_]+)"', own.group(1))) | set(
        re.findall(r"(?m)^\s+([A-Z_]+)\s*=", shared.group(1))
    )
