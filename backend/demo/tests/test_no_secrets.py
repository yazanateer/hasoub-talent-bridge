"""No real secret, credential or personal data in the demo files (12.16)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
FILES = [
    *sorted((ROOT / "demo").glob("*.py")),
    ROOT / ".env.example",
    REPO / "docs" / "demo" / "demo-script.md",
    REPO / "docs" / "demo" / "manual-checklist.md",
]
SECRET_PATTERNS = [
    re.compile(r"AKIA[0-9A-Z]{16}"),  # AWS access key id
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(secret|token|api[_-]?key)\s*[:=]\s*['\"]?[A-Za-z0-9/+]{32,}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
ALLOWED_DOMAINS = {"example.org", "example.com"}


def test_no_secret_looking_strings() -> None:
    for path in FILES:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in SECRET_PATTERNS:
            assert not pattern.search(text), f"{path.name}: {pattern.pattern}"


def test_only_documentation_email_domains() -> None:
    for path in FILES:
        if not path.exists():
            continue
        for match in EMAIL.finditer(path.read_text(encoding="utf-8")):
            assert match.group(1) in ALLOWED_DOMAINS, f"{path.name}: {match.group(0)}"
