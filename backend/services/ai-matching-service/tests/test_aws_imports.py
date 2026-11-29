"""AWS SDKs stay inside the Cloud_Implementation modules (infra-baseline 1.5; 4.10).

The local setup must work with no cloud account and no AWS code on its path:
`boto3`, `botocore` and their relatives may be imported only by the modules the
infra-baseline design names as ai-matching-service's cloud implementations. Any other module
that imports them fails this test.
"""

import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "app"
AWS_SDKS = frozenset({"boto3", "botocore", "aioboto3", "aiobotocore", "s3transfer"})
# Paths relative to SOURCE, from the design's "Cloud implementations" table.
CLOUD_MODULES = frozenset(
    {"services/queue_sqs.py", "services/model_client_bedrock.py", "services/embeddings_bedrock.py"}
)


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
