from app.core.config import Settings
from app.services.errors import ValidationFailed

# Upper bound so a request cannot make the service hash arbitrarily large input.
PASSWORD_MAX_LENGTH = 1024


def check_password_policy(password: str, settings: Settings, *, field: str = "password") -> None:
    """Raise ValidationFailed naming ``field`` when the password breaks the policy."""
    if not password or not password.strip():
        raise ValidationFailed("Password is required.", field=field)
    if len(password) < settings.auth_password_min_length:
        raise ValidationFailed(
            f"Password must be at least {settings.auth_password_min_length} characters.",
            field=field,
        )
    if len(password) > PASSWORD_MAX_LENGTH:
        raise ValidationFailed(
            f"Password must be at most {PASSWORD_MAX_LENGTH} characters.", field=field
        )


def normalize_email(email: str) -> str:
    return email.strip().lower()
