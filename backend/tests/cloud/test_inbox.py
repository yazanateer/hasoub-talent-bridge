"""The inbox and AWS helpers' own tests: no Environment, no mailbox, no AWS."""

import email
from email.message import EmailMessage
from typing import Any

import pytest
from awskit import (
    Aws,
    from_environment,
    running_tasks,
    sent_last_24_hours,
    stop_tasks,
    wait_stopped,
)
from botocore.stub import Stubber
from harness import CaughtEmail, SmtpCatcher
from inbox import ImapInbox, NotReceived, SmtpInbox, body_of, reset_token

ADDRESS = "cloudcheck.ab12cd34.inbox@example.org"


def _message(text: str, to: str = ADDRESS) -> EmailMessage:
    message = EmailMessage()
    message["To"] = to
    message.set_content(text)
    return message


def test_the_token_is_read_from_the_reset_link() -> None:
    text = "Reset: https://dev.example.org/reset-password?token=abc_DEF-123.x~y%2B and bye"
    assert reset_token(text) == "abc_DEF-123.x~y%2B"


def test_an_email_without_the_link_is_named_as_such() -> None:
    with pytest.raises(AssertionError, match="holds no /reset-password"):
        reset_token("Hello, nothing to see here")


def test_body_of_joins_the_text_parts_and_decodes_them() -> None:
    message = EmailMessage()
    message.set_content("plain part: café")
    message.add_alternative("<p>html part</p>", subtype="html")
    text = body_of(message)
    assert "plain part: café" in text
    assert "html part" in text


def test_the_smtp_inbox_returns_only_the_message_after_the_mark() -> None:
    catcher = SmtpCatcher()
    inbox = SmtpInbox(catcher)
    catcher.emails.append(CaughtEmail([ADDRESS], _message("old")))
    mark = inbox.mark(ADDRESS)
    assert mark == 1
    catcher.emails.append(CaughtEmail(["other@example.org"], _message("other")))
    catcher.emails.append(CaughtEmail([ADDRESS], _message("new")))
    assert "new" in inbox.wait(ADDRESS, mark, timeout=1, interval=0)


def test_the_smtp_inbox_says_when_nothing_came() -> None:
    inbox = SmtpInbox(SmtpCatcher())
    with pytest.raises(NotReceived, match="nothing for"):
        inbox.wait(ADDRESS, 0, timeout=0, interval=0)


class FakeImap:
    """Just enough of imaplib's client: a mailbox of (uid, message) pairs."""

    mailbox: list[tuple[int, EmailMessage]] = []

    def __init__(self, host: str) -> None:
        self.host = host
        self.selected = ""

    def login(self, user: str, password: str) -> tuple[str, list[bytes]]:
        assert (user, password) == ("team@example.org", "app-password")
        return "OK", []

    def select(self, name: str, readonly: bool = False) -> tuple[str, list[bytes]]:
        assert readonly, "a check must not change the mailbox"
        self.selected = name
        return "OK", [b"1"]

    def uid(self, command: str, *args: str) -> tuple[str, list[Any]]:
        if command == "SEARCH":
            assert args[:2] == ("TO", f'"{ADDRESS}"')
            ids = [str(uid).encode() for uid, m in self.mailbox if ADDRESS in str(m["To"])]
            return "OK", [b" ".join(ids)]
        assert command == "FETCH"
        uid = int(args[0])
        for number, message in self.mailbox:
            if number == uid:
                return "OK", [(b"1 (RFC822 {n})", message.as_bytes()), b")"]
        return "NO", []

    def logout(self) -> tuple[str, list[bytes]]:
        return "BYE", []


def _imap() -> ImapInbox:
    return ImapInbox("imap.example.org", "team@example.org", "app-password", connect=FakeImap)  # type: ignore[arg-type]


def test_the_imap_inbox_marks_the_newest_message_and_waits_for_a_newer_one() -> None:
    FakeImap.mailbox = [(7, _message("old one")), (9, _message("older still", "x@example.org"))]
    inbox = _imap()
    assert inbox.mark(ADDRESS) == 7
    FakeImap.mailbox.append((12, _message("the new one")))
    assert "the new one" in inbox.wait(ADDRESS, 7, timeout=1, interval=0)


def test_the_imap_inbox_says_when_nothing_came() -> None:
    FakeImap.mailbox = [(3, _message("old"))]
    inbox = _imap()
    with pytest.raises(NotReceived, match="the team's inbox"):
        inbox.wait(ADDRESS, 3, timeout=0, interval=0)


def test_an_empty_mailbox_marks_zero() -> None:
    FakeImap.mailbox = []
    assert _imap().mark(ADDRESS) == 0


def test_the_aws_names_follow_the_environment() -> None:
    aws = Aws(region="eu-central-1", env_name="staging")
    assert aws.cluster == "hasoub-staging"
    assert aws.worker_service == "hasoub-staging-ai-matching-worker"


def test_aws_access_needs_a_region(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLOUD_AWS_REGION", raising=False)
    assert from_environment() is None
    monkeypatch.setenv("CLOUD_AWS_REGION", "eu-central-1")
    monkeypatch.setenv("CLOUD_ENV_NAME", "")
    found = from_environment()
    assert found is not None
    assert (found.region, found.env_name) == ("eu-central-1", "dev")


def _ecs() -> Any:
    import boto3

    return boto3.client(
        "ecs", region_name="eu-central-1", aws_access_key_id="x", aws_secret_access_key="y"
    )


def test_running_tasks_reads_every_page() -> None:
    ecs = _ecs()
    with Stubber(ecs) as stub:
        stub.add_response(
            "list_tasks",
            {"taskArns": ["arn:a"], "nextToken": "n"},
            {"cluster": "c", "serviceName": "s", "desiredStatus": "RUNNING"},
        )
        stub.add_response(
            "list_tasks",
            {"taskArns": ["arn:b"]},
            {"cluster": "c", "serviceName": "s", "desiredStatus": "RUNNING", "nextToken": "n"},
        )
        assert running_tasks(ecs, "c", "s") == {"arn:a", "arn:b"}


def test_stop_tasks_stops_each_with_the_reason() -> None:
    ecs = _ecs()
    with Stubber(ecs) as stub:
        for arn in ("arn:a", "arn:b"):
            stub.add_response(
                "stop_task",
                {"task": {"taskArn": arn}},
                {"cluster": "c", "task": arn, "reason": "why"},
            )
        stop_tasks(ecs, "c", {"arn:b", "arn:a"}, "why")


def test_wait_stopped_returns_when_all_are_stopped_and_names_the_ones_up() -> None:
    ecs = _ecs()
    with Stubber(ecs) as stub:
        stub.add_response(
            "describe_tasks",
            {"tasks": [{"taskArn": "arn:a", "lastStatus": "STOPPED"}]},
            {"cluster": "c", "tasks": ["arn:a"]},
        )
        wait_stopped(ecs, "c", {"arn:a"}, timeout=1, interval=0)
    with Stubber(ecs) as stub:
        stub.add_response(
            "describe_tasks",
            {"tasks": [{"taskArn": "arn:a", "lastStatus": "DEACTIVATING"}]},
            {"cluster": "c", "tasks": ["arn:a"]},
        )
        with pytest.raises(AssertionError, match=r"arn:a.*not STOPPED within"):
            wait_stopped(ecs, "c", {"arn:a"}, timeout=0, interval=0)


def test_the_ses_send_count_is_read_from_the_account() -> None:
    import boto3

    sesv2 = boto3.client(
        "sesv2", region_name="eu-central-1", aws_access_key_id="x", aws_secret_access_key="y"
    )
    with Stubber(sesv2) as stub:
        stub.add_response("get_account", {"SendQuota": {"SentLast24Hours": 12.0}})
        assert sent_last_24_hours(sesv2) == 12.0


def test_parsing_a_real_message_round_trip() -> None:
    raw = _message("see https://x/reset-password?token=tok123").as_bytes()
    assert reset_token(body_of(email.message_from_bytes(raw))) == "tok123"
