"""AWS SDKs stay inside the Cloud_Implementation modules (infra-baseline 1.5; 4.10).

The local setup must work with no cloud account and no AWS code on its path:
`boto3`, `botocore` and their relatives may be imported only by the modules the
infra-baseline design names as identity-service's cloud implementations. Any other module
that imports them fails this test.
"""

import ast
import os
import subprocess
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "app"
AWS_SDKS = frozenset({"boto3", "botocore", "aioboto3", "aiobotocore", "s3transfer"})
# Paths relative to SOURCE, from the design's "Cloud implementations" table.
CLOUD_MODULES = frozenset({"services/auth_provider/cognito.py"})


def _imported_roots(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def test_no_aws_sdk_import_outside_the_cloud_modules() -> None:
    offenders = sorted(
        relative
        for path in SOURCE.rglob("*.py")
        if (relative := path.relative_to(SOURCE).as_posix()) not in CLOUD_MODULES
        and _imported_roots(path) & AWS_SDKS
    )
    assert offenders == [], f"AWS SDK imported outside the cloud modules: {offenders}"


def test_the_scan_sees_the_source() -> None:
    assert any(SOURCE.rglob("*.py")), SOURCE


def test_the_local_setup_never_loads_an_aws_sdk() -> None:
    """The cloud provider is imported only when selected (infra-baseline 2.8)."""
    probe = (
        "import sys\n"
        "from app.main import create_app\n"
        "create_app()\n"
        "loaded = sorted(n for n in sys.modules if n.split('.')[0] in "
        f"{sorted(AWS_SDKS)!r})\n"
        "print(loaded)\n"
    )
    env = {
        **os.environ,
        "DATABASE_URL": "postgresql+asyncpg://x:x@localhost/x",
        "AUTH_PROVIDER": "local",
        "EMAIL_SENDER": "local",
        "GOOGLE_SIGN_IN_ENABLED": "false",
        "SENTRY_DSN": "disabled",
    }
    result = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=SOURCE.parent,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip().splitlines()[-1] == "[]"
