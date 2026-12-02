"""Where the checks read an email that was sent (infra-baseline 5.2; requirement 8.2).

Locally every message lands in the harness's SMTP catcher, the Local_Email_Sink. In an
Environment the mail goes through SES, and the only place a check can read it is a real
mailbox the team owns and has verified in SES while the account is in its sandbox: the
``ImapInbox``. Both answer the same two questions: how many messages for this address are
there already (``mark``), and which one is new (``wait``).
"""

import email
import imaplib
import re
import time
from dataclasses import dataclass
from email.message import Message
from typing import Protocol

from harness import SmtpCatcher

RESET_TOKEN = re.compile(r"reset-password\?token=([A-Za-z0-9_.~%-]+)")


class Inbox(Protocol):
    where: str

    def mark(self, address: str) -> int: ...

    def wait(self, address: str, mark: int, *, timeout: float, interval: float) -> str:
        """The text of the first message for ``address`` after ``mark``."""
        ...


class NotReceived(AssertionError):
    """No new message arrived in time."""


def body_of(message: Message) -> str:
    """The readable text of a message: its text parts, decoded, joined."""
    parts: list[str] = []
    for part in message.walk():
        if part.get_content_maintype() != "text":
            continue
        payload = part.get_payload(decode=True)
        if isinstance(payload, bytes):
            parts.append(payload.decode(part.get_content_charset() or "utf-8", errors="replace"))
    return "\n".join(parts)


def reset_token(text: str) -> str:
    """The token in a password-reset link, or an AssertionError saying there is none."""
    found = RESET_TOKEN.search(text)
    if found is None:
        raise AssertionError("the email holds no /reset-password?token= link")
    return found.group(1)


@dataclass
class SmtpInbox:
    """The local stack's Local_Email_Sink."""

    catcher: SmtpCatcher
    where: str = "the local SMTP sink"

    def mark(self, address: str) -> int:
        return len(self.catcher.to(address))

    def wait(self, address: str, mark: int, *, timeout: float, interval: float) -> str:
        deadline = time.monotonic() + timeout
        while True:
            caught = self.catcher.to(address)
            if len(caught) > mark:
                return str(caught[mark].body)
            if time.monotonic() >= deadline:
                raise NotReceived(f"nothing for {address} in {self.where} within {timeout:.0f}s")
            time.sleep(interval)


@dataclass
class ImapInbox:
    """A real mailbox, read over IMAP with the account's own password."""

    host: str
    user: str
    password: str
    where: str = "the team's inbox"
    connect: type[imaplib.IMAP4] = imaplib.IMAP4_SSL

    def _uids(self, client: imaplib.IMAP4, address: str) -> list[int]:
        status, data = client.uid("SEARCH", "TO", f'"{address}"')
        if status != "OK" or not data or data[0] is None:
            return []
        return [int(uid) for uid in data[0].split()]

    def mark(self, address: str) -> int:
        client = self.connect(self.host)
        try:
            client.login(self.user, self.password)
            client.select("INBOX", readonly=True)
            uids = self._uids(client, address)
            return max(uids, default=0)
        finally:
            client.logout()

    def wait(self, address: str, mark: int, *, timeout: float, interval: float) -> str:
        deadline = time.monotonic() + timeout
        while True:
            client = self.connect(self.host)
            try:
                client.login(self.user, self.password)
                client.select("INBOX", readonly=True)
                newer = [uid for uid in self._uids(client, address) if uid > mark]
                if newer:
                    status, data = client.uid("FETCH", str(min(newer)), "(RFC822)")
                    if status == "OK" and data and isinstance(data[0], tuple):
                        return body_of(email.message_from_bytes(data[0][1]))
            finally:
                client.logout()
            if time.monotonic() >= deadline:
                raise NotReceived(f"nothing for {address} in {self.where} within {timeout:.0f}s")
            time.sleep(interval)
