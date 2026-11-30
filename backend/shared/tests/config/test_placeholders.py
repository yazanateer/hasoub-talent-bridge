"""placeholder_credential: the shared rule behind every Service's start-up refusal (2.12)."""

from pathlib import Path

import pytest

from shared.config.placeholders import (
    placeholder_credential,
    placeholder_refusal,
    read_env_example,
)

PLACEHOLDERS = {"API_KEY": {"local-key"}, "DATABASE_URL": {"postgresql://u:changeme@h/db"}}


@pytest.mark.parametrize("app_env", ["aws-dev", "prod", "Dev", ""])
def test_a_local_value_outside_dev_is_named(app_env: str) -> None:
    in_use = {"DATABASE_URL": "postgresql://u:real@h/db", "API_KEY": "local-key"}

    assert placeholder_credential(app_env, in_use, PLACEHOLDERS) == "API_KEY"


def test_the_first_local_value_is_named() -> None:
    in_use = {"DATABASE_URL": "postgresql://u:changeme@h/db", "API_KEY": "local-key"}

    assert placeholder_credential("aws-dev", in_use, PLACEHOLDERS) == "DATABASE_URL"


def test_dev_accepts_every_local_value() -> None:
    in_use = {"DATABASE_URL": "postgresql://u:changeme@h/db", "API_KEY": "local-key"}

    assert placeholder_credential("dev", in_use, PLACEHOLDERS) is None


@pytest.mark.parametrize("value", [None, "", "a-real-secret"])
def test_unset_and_real_values_pass(value: str | None) -> None:
    assert placeholder_credential("aws-dev", {"API_KEY": value}, PLACEHOLDERS) is None


def test_a_credential_without_a_placeholder_list_is_a_programming_error() -> None:
    with pytest.raises(KeyError):
        placeholder_credential("aws-dev", {"UNLISTED": "x"}, PLACEHOLDERS)


def test_the_refusal_names_the_setting_and_never_a_value() -> None:
    message = placeholder_refusal("API_KEY")

    assert "API_KEY" in message
    assert "local-key" not in message


def test_read_env_example_skips_comments_and_blank_lines(tmp_path: Path) -> None:
    example = tmp_path / ".env.example"
    example.write_text(
        "# a comment\n\nAPI_KEY=local-key\nDATABASE_URL=postgresql://u:p@h/db?x=1\nEMPTY=\n",
        encoding="utf-8",
    )

    assert read_env_example(example) == {
        "API_KEY": "local-key",
        "DATABASE_URL": "postgresql://u:p@h/db?x=1",
        "EMPTY": "",
    }
