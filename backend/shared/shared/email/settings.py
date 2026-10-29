"""Email_Capability settings.

A plain pydantic model: an owning service's ``Settings`` (a pydantic-settings
``BaseSettings``) inherits these fields and so reads them from environment
variables. Every key has a local default, so no key's absence blocks local
development, and none is an AWS key.
"""

from pydantic import BaseModel, Field


class EmailSettings(BaseModel):
    # Selects the Email_Sender_Implementation; validated by build_email_sender.
    email_sender: str = "local"
    email_dedup_window_seconds: int = Field(default=600, ge=0)
    email_max_attempts: int = Field(default=3, ge=1)
    # Base URL of the links embedded in messages (the frontend origin).
    email_link_base_url: str = "http://localhost:5173"
    # LocalEmailSink mode: `console` logs each message, `smtp` hands it to a local catcher.
    email_local_sink_mode: str = "console"
    email_local_smtp_url: str = "smtp://localhost:1025"
