"""Pure mapper from an Account and its optional Referrer_Profile to a Referrer_Standing."""

from app.models.account import Account
from app.models.enums import Role
from app.models.referrer_profile import ReferrerProfile
from app.schemas.referrer_standing import ReferrerStandingRead


def standing_from(
    account: Account | None, profile: ReferrerProfile | None
) -> ReferrerStandingRead | None:
    """``None`` (not found) for an unknown account or one whose role is not Referrer.

    ``account_state`` is deliberately ignored: a Disabled Referrer still reports
    its approval state (5.8); job-service blocks it because ``/auth/me`` is 401.
    """
    if account is None or account.role is not Role.REFERRER:
        return None
    if profile is None:
        return ReferrerStandingRead(
            account_id=account.id,
            role=Role.REFERRER,
            approval_state=None,
            full_name=None,
            company_name=None,
        )
    return ReferrerStandingRead(
        account_id=account.id,
        role=Role.REFERRER,
        approval_state=profile.approval_state,
        full_name=profile.full_name,
        company_name=profile.company_name,
    )
