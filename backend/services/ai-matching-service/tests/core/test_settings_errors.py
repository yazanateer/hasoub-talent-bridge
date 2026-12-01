"""A settings error never echoes the values it was given (requirement 5.4).

Pydantic puts the input into a validation error's text by default: the one field's
value, or for a model validator every setting, Service_Credentials included. Settings
sets ``hide_input_in_errors``, so start-up errors and logs carry names, not values.
"""

import pytest
from pydantic import ValidationError

from app.core.config import Settings

MARKER = "secret-marker-0b9f2d"
DB = "postgresql+asyncpg://svc:a-real-looking-password@db.example:5432/svc"


def _an_int_setting() -> str:
    return next(name for name, field in Settings.model_fields.items() if field.annotation is int)


def test_a_field_error_does_not_echo_its_value() -> None:
    with pytest.raises(ValidationError) as raised:
        Settings.model_validate({"database_url": DB, _an_int_setting(): MARKER})

    assert MARKER not in str(raised.value)
    assert "a-real-looking-password" not in str(raised.value)


def test_a_model_validator_error_does_not_echo_any_setting() -> None:
    # The placeholder check is a model validator: its error used to carry every input.
    with pytest.raises(ValidationError) as raised:
        Settings.model_validate(
            {
                "database_url": DB,
                "app_env": "aws-dev",
                "internal_service_key": "dev-internal-key",
                "job_alert_link_secret": MARKER,
            }
        )

    assert "INTERNAL_SERVICE_KEY" in str(raised.value)
    assert MARKER not in str(raised.value)
    assert "a-real-looking-password" not in str(raised.value)
