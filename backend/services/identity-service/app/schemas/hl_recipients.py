"""HL_Notification_Recipients internal contract, v1 (threads Requirements 14.11, 19.6).

Service-to-service only. Each item carries exactly the Account_Identifier, the
email address and the Recipient_Locale of one Active HL_Admin, and no other
account field: no password, role-change or account-state data.
"""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict


class HlRecipientRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: uuid.UUID
    email: str
    locale: Literal["en", "ar", "he"]


class HlRecipientsRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Ordered by account id; empty when no HL_Admin account is Active.
    recipients: list[HlRecipientRead]
