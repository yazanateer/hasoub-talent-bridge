"""Errors raised by the capability before any Send_Attempt.

Delivery failures are never raised; they are recorded as a Delivery_State.
"""

from collections.abc import Iterable


class EmailCapabilityError(Exception):
    """Base class for errors raised before a Send_Attempt."""


class EmailValidationError(EmailCapabilityError):
    def __init__(self, missing_fields: Iterable[str]) -> None:
        self.missing_fields = tuple(missing_fields)
        super().__init__(f"send request is missing: {', '.join(self.missing_fields)}")


class UnknownTemplateError(EmailCapabilityError):
    def __init__(self, template_id: str) -> None:
        self.template_id = template_id
        super().__init__(f"unknown email template {template_id!r}")


class TemplateDataError(EmailCapabilityError):
    """The typed template data does not fit the template."""


class EmailSenderConfigError(RuntimeError):
    """The email-sender configuration is missing or invalid; the service must not start."""
