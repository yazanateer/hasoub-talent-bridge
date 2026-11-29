"""SesEmailSender: the cloud Email_Sender_Implementation (infra-baseline 2.1).

Delivers one ``RenderedMessage`` through Amazon SES v2 as a raw MIME message,
built exactly as ``LocalEmailSink`` builds it for its SMTP catcher: plain-text
body, ``Content-Language``, and each attachment with its media type, filename
and parameters (``method=REQUEST`` for an invitation). One raw path serves
messages with and without attachments, so an attachment is never dropped.

Outcomes, so the DeliveryEngine's retry rules apply unchanged (requirement 4.2):

- accepted by SES -> ``SENT``;
- throttling, a paused account, a 5xx or a network failure -> ``TRANSIENT_FAILURE``;
- a rejected message or address, an unverified sender, any other 4xx -> ``TERMINAL_FAILURE``.

``send`` never raises for a delivery problem and never logs or reports the
message body; an outcome's detail is the SES error code only. boto3 is imported
in this module only (infra-baseline 1.5).
"""

import asyncio
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from ..errors import EmailSenderConfigError
from ..interface import OutcomeKind, SendOutcome
from ..messages import RenderedMessage
from ..mime import build_mime

# SES error codes worth another attempt; any other 4xx is final.
TRANSIENT_CODES = frozenset(
    {
        "Throttling",
        "ThrottlingException",
        "TooManyRequestsException",
        "LimitExceededException",
        "SendingPausedException",
        "ServiceUnavailable",
        "InternalFailure",
    }
)


def outcome_for(error: ClientError) -> SendOutcome:
    """Map an SES error to an outcome; the detail is the error code, never the body."""
    code = str(error.response.get("Error", {}).get("Code") or "Unknown")
    status = int(error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") or 0)
    if code in TRANSIENT_CODES or status >= 500:
        return SendOutcome(OutcomeKind.TRANSIENT_FAILURE, f"SES {code}")
    return SendOutcome(OutcomeKind.TERMINAL_FAILURE, f"SES {code}")


class SesEmailSender:
    name = "ses"

    def __init__(
        self,
        *,
        sender_address: str,
        configuration_set: str,
        region: str,
        client: Any = None,
    ) -> None:
        missing = [
            setting
            for setting, value in (
                ("SES_SENDER_ADDRESS", sender_address),
                ("SES_CONFIGURATION_SET", configuration_set),
                ("CLOUD_REGION", region),
            )
            if not value.strip()
        ]
        if missing:
            raise EmailSenderConfigError(
                f"EMAIL_SENDER='ses' needs {', '.join(missing)}; set it in the environment"
            )
        self._sender = sender_address.strip()
        self._configuration_set = configuration_set.strip()
        self._client = client or boto3.client(
            "sesv2",
            region_name=region.strip(),
            config=Config(retries={"mode": "standard", "max_attempts": 2}),
        )

    async def send(self, message: RenderedMessage) -> SendOutcome:
        raw = build_mime(message, self._sender).as_bytes()
        try:
            response = await asyncio.to_thread(
                self._client.send_email,
                FromEmailAddress=self._sender,
                Destination={"ToAddresses": [message.recipient_email]},
                Content={"Raw": {"Data": raw}},
                ConfigurationSetName=self._configuration_set,
            )
        except ClientError as error:
            return outcome_for(error)
        except BotoCoreError as error:
            # Connection, timeout or endpoint problems: worth another attempt.
            return SendOutcome(OutcomeKind.TRANSIENT_FAILURE, f"SES {type(error).__name__}")
        return SendOutcome(OutcomeKind.SENT, f"SES message {response.get('MessageId', '')}")
