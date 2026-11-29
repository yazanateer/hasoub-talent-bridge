"""SesEmailSender: outcomes, settings and isolation (infra-baseline 2.1; 4.2, 4.8, 4.10)."""

import subprocess
import sys
from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from botocore.exceptions import EndpointConnectionError
from botocore.stub import ANY, Stubber
from moto import mock_aws

from shared.email.errors import EmailSenderConfigError
from shared.email.interface import OutcomeKind
from shared.email.messages import RenderedMessage
from shared.email.senders import KNOWN_SENDERS, build_email_sender
from shared.email.senders.ses import SesEmailSender
from shared.email.settings import EmailSettings

REGION = "eu-central-1"
SENDER = "no-reply@example.org"
BODY = "Your one-on-one with HasoubLabs is on Sunday."


def message() -> RenderedMessage:
    return RenderedMessage(
        recipient_email="dana@example.org",
        subject="Subject",
        body=BODY,
        locale="ar",
        direction="rtl",
        idempotency_key="k",
        correlation_ref="ref",
    )


@pytest.fixture
def stubbed() -> Iterator[tuple[SesEmailSender, Stubber]]:
    client = boto3.client(
        "sesv2", region_name=REGION, aws_access_key_id="x", aws_secret_access_key="x"
    )
    stubber = Stubber(client)
    with stubber:
        yield (
            SesEmailSender(
                sender_address=SENDER, configuration_set="cs", region=REGION, client=client
            ),
            stubber,
        )


EXPECTED = {
    "FromEmailAddress": SENDER,
    "Destination": {"ToAddresses": ["dana@example.org"]},
    "Content": {"Raw": {"Data": ANY}},
    "ConfigurationSetName": "cs",
}


async def test_an_accepted_message_is_sent(stubbed: tuple[SesEmailSender, Stubber]) -> None:
    sender, stubber = stubbed
    stubber.add_response("send_email", {"MessageId": "m-1"}, EXPECTED)

    outcome = await sender.send(message())

    assert outcome.kind is OutcomeKind.SENT and outcome.detail == "SES message m-1"
    stubber.assert_no_pending_responses()


@pytest.mark.parametrize(
    ("code", "status", "kind"),
    [
        ("TooManyRequestsException", 429, OutcomeKind.TRANSIENT_FAILURE),
        ("Throttling", 400, OutcomeKind.TRANSIENT_FAILURE),
        ("SendingPausedException", 400, OutcomeKind.TRANSIENT_FAILURE),
        ("InternalFailure", 500, OutcomeKind.TRANSIENT_FAILURE),
        ("SomethingNew", 503, OutcomeKind.TRANSIENT_FAILURE),
        ("MessageRejected", 400, OutcomeKind.TERMINAL_FAILURE),
        ("MailFromDomainNotVerifiedException", 400, OutcomeKind.TERMINAL_FAILURE),
        ("BadRequestException", 400, OutcomeKind.TERMINAL_FAILURE),
        ("AccountSuspendedException", 400, OutcomeKind.TERMINAL_FAILURE),
    ],
)
async def test_each_ses_error_maps_to_the_engine_outcome(
    stubbed: tuple[SesEmailSender, Stubber], code: str, status: int, kind: OutcomeKind
) -> None:
    sender, stubber = stubbed
    stubber.add_client_error("send_email", code, "a body would never be here", status)

    outcome = await sender.send(message())

    assert outcome.kind is kind
    assert outcome.detail == f"SES {code}"
    assert BODY not in (outcome.detail or "")


async def test_a_network_failure_is_transient_and_never_raised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Unreachable:
        def send_email(self, **_: Any) -> None:
            raise EndpointConnectionError(endpoint_url="https://email.example.invalid")

    sender = SesEmailSender(
        sender_address=SENDER, configuration_set="cs", region=REGION, client=Unreachable()
    )

    outcome = await sender.send(message())

    assert outcome.kind is OutcomeKind.TRANSIENT_FAILURE
    assert outcome.detail == "SES EndpointConnectionError"


async def test_an_unverified_sender_is_a_terminal_failure() -> None:
    with mock_aws():
        boto3.client("sesv2", region_name=REGION).create_configuration_set(
            ConfigurationSetName="cs"
        )
        sender = SesEmailSender(
            sender_address="unverified@example.org", configuration_set="cs", region=REGION
        )

        outcome = await sender.send(message())

    assert outcome.kind is OutcomeKind.TERMINAL_FAILURE
    assert outcome.detail == "SES MessageRejected"


async def test_the_raw_message_carries_the_body_and_the_language() -> None:
    sent: dict[str, Any] = {}

    class Recording:
        def send_email(self, **kwargs: Any) -> dict[str, str]:
            sent.update(kwargs)
            return {"MessageId": "m-2"}

    sender = SesEmailSender(
        sender_address=SENDER, configuration_set="cs", region=REGION, client=Recording()
    )
    await sender.send(message())

    raw = sent["Content"]["Raw"]["Data"].decode()
    assert "Content-Language: ar" in raw and f"From: {SENDER}" in raw
    assert sent["ConfigurationSetName"] == "cs"


@pytest.mark.parametrize(
    ("missing", "values"),
    [
        ("SES_SENDER_ADDRESS", {"sender_address": " "}),
        ("SES_CONFIGURATION_SET", {"configuration_set": ""}),
        ("CLOUD_REGION", {"region": ""}),
    ],
)
def test_a_missing_setting_fails_startup_naming_it(missing: str, values: dict[str, str]) -> None:
    settings = {"sender_address": SENDER, "configuration_set": "cs", "region": REGION} | values
    with pytest.raises(EmailSenderConfigError, match=missing):
        SesEmailSender(**settings)


def test_the_factory_builds_ses_from_settings() -> None:
    assert KNOWN_SENDERS == ("local", "ses")
    settings = EmailSettings(
        email_sender="ses",
        ses_sender_address=SENDER,
        ses_configuration_set="cs",
        cloud_region=REGION,
    )
    with mock_aws():
        assert isinstance(build_email_sender(settings), SesEmailSender)
    with pytest.raises(EmailSenderConfigError, match="SES_SENDER_ADDRESS"):
        build_email_sender(EmailSettings(email_sender="ses", cloud_region=REGION))


def test_the_local_sender_never_loads_boto3() -> None:
    """4.10: selecting the local sender imports no AWS code."""
    script = (
        "import sys\n"
        "from shared.email.senders import build_email_sender\n"
        "from shared.email.settings import EmailSettings\n"
        "build_email_sender(EmailSettings())\n"
        "assert 'boto3' not in sys.modules and 'botocore' not in sys.modules, 'boto3 loaded'\n"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
