"""Email, sent and received (infra-baseline 5.2; requirements 8.2, 8.3).

Two checks, each on a password-reset email, which the product sends from a public call:

* **received:** the email reaches a mailbox that can be read, carries a working reset link,
  and the new password signs in. Locally the mailbox is the Local_Email_Sink. In an
  Environment it is the team's own address, verified in SES while the account is in its
  sandbox, read over IMAP (see the README for ``CLOUD_INBOX_*``).
* **simulator:** an email to the SES mailbox simulator, which accepts and delivers nothing
  anywhere, is counted by SES. This exercises the real send path without a mailbox.

The product answers a reset request with 202 whether or not anything was sent, so what
happened afterwards is read from the mailbox and from SES, not from the response.
"""

import os
import time

import pytest
from awskit import Aws, sent_last_24_hours
from cloudkit import ensure_account, expect, login
from conftest import RunState, Target
from inbox import Inbox, NotReceived, reset_token

pytestmark = pytest.mark.cloud

EMAIL_TIMEOUT = float(os.getenv("CLOUD_EMAIL_TIMEOUT_SECONDS", "300"))
INTERVAL = float(os.getenv("CLOUD_POLL_INTERVAL_SECONDS", "5"))


def _password(run_id: str) -> str:
    return f"Cc-{run_id}-Zx9!kQ2m"


def test_the_reset_email_is_received_and_its_link_works(
    target: Target, run_id: str, run_state: RunState, inbox: Inbox | None, inbox_address: str
) -> None:
    if inbox is None or not inbox_address:
        pytest.skip(
            "no mailbox to read: set CLOUD_INBOX_IMAP_HOST, CLOUD_INBOX_IMAP_USER and "
            "CLOUD_INBOX_IMAP_PASSWORD (and CLOUD_INBOX_ADDRESS if it differs from the user)"
        )
    identity = target.stack.identity
    admin = login(identity, target.admin_email, target.admin_password, "the existing HL_Admin")
    run_state.accounts[inbox_address] = ensure_account(
        identity, admin, inbox_address, _password(run_id), "Candidate"
    )

    mark = inbox.mark(inbox_address)
    expect(
        identity.post("/auth/password-reset/request", json={"email": inbox_address}),
        202,
        "identity-service POST /auth/password-reset/request",
    )
    try:
        text = inbox.wait(inbox_address, mark, timeout=EMAIL_TIMEOUT, interval=INTERVAL)
    except NotReceived as missing:
        raise AssertionError(
            f"email: the password-reset email to {inbox_address} was not received ({missing}); "
            f"local delivers it to the Local_Email_Sink (EMAIL_SENDER, SES, the sender's "
            f"verification, the configuration set)"
        ) from None
    token = reset_token(text)

    new_password = f"Cc-{run_id}-Nw7!pR4t"
    expect(
        identity.post(
            "/auth/password-reset/confirm", json={"token": token, "password": new_password}
        ),
        204,
        "identity-service POST /auth/password-reset/confirm with the emailed token",
    )
    login(identity, inbox_address, new_password, "the account after its password reset")


def test_an_email_to_the_ses_simulator_is_counted_by_ses(
    target: Target, run_id: str, run_state: RunState, aws: Aws | None
) -> None:
    if target.where != "cloud":
        pytest.skip("SES exists only in an Environment")
    if aws is None:
        pytest.skip("SES's send count needs AWS access: set CLOUD_AWS_REGION")
    identity = target.stack.identity
    # `+label` addresses the simulator's success mailbox and keeps each run's account unique.
    address = f"success+cloudcheck{run_id}@simulator.amazonses.com"
    admin = login(identity, target.admin_email, target.admin_password, "the existing HL_Admin")
    run_state.accounts[address] = ensure_account(
        identity, admin, address, _password(run_id), "Candidate"
    )

    sesv2 = aws.sesv2()
    before = sent_last_24_hours(sesv2)
    expect(
        identity.post("/auth/password-reset/request", json={"email": address}),
        202,
        "identity-service POST /auth/password-reset/request",
    )
    deadline = time.monotonic() + EMAIL_TIMEOUT
    after = sent_last_24_hours(sesv2)
    while after <= before:
        if time.monotonic() >= deadline:
            raise AssertionError(
                f"email: SES counted no new send after a reset request for {address} within "
                f"{EMAIL_TIMEOUT:.0f}s (SentLast24Hours stayed {after:.0f}); local sends it to "
                "the sink at once (the delivery engine, the SES permissions, the sender identity)"
            )
        time.sleep(INTERVAL)
        after = sent_last_24_hours(sesv2)
