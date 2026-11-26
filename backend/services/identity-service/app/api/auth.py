from typing import Any

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_account_service, get_auth_service, get_current_session
from app.db.session import get_session
from app.schemas.auth import (
    AcceptedResponse,
    AccountRead,
    EmailRequest,
    LoginRequest,
    PasswordResetConfirmRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    VerifyEmailRequest,
)
from app.schemas.errors import ErrorResponse
from app.services.accounts import AccountService
from app.services.auth import AuthService, IssuedSession
from app.services.google.links import has_google_link
from app.services.session import Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (400, 401, 403, 409, 422)
}


def _tokens(issued: IssuedSession) -> TokenResponse:
    return TokenResponse(
        access_token=issued.access_token,
        refresh_token=issued.refresh_token,
        expires_in=issued.expires_in,
    )


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=AccountRead,
    responses=_errors,
)
async def register(
    body: RegisterRequest,
    auth: AuthService = Depends(get_auth_service),  # noqa: B008
) -> AccountRead:
    account = await auth.register(email=body.email, password=body.password, role=body.role)
    return AccountRead.model_validate(account)


@router.post("/verify-email", response_model=AccountRead, responses=_errors)
async def verify_email(
    body: VerifyEmailRequest,
    auth: AuthService = Depends(get_auth_service),  # noqa: B008
) -> AccountRead:
    return AccountRead.model_validate(await auth.verify_email(body.token))


@router.post(
    "/resend-verification",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AcceptedResponse,
    responses=_errors,
)
async def resend_verification(
    body: EmailRequest,
    auth: AuthService = Depends(get_auth_service),  # noqa: B008
) -> AcceptedResponse:
    await auth.resend_verification(body.email)
    return AcceptedResponse()


@router.post("/login", response_model=TokenResponse, responses=_errors)
async def login(
    body: LoginRequest,
    request: Request,
    auth: AuthService = Depends(get_auth_service),  # noqa: B008
) -> TokenResponse:
    source = request.client.host if request.client else None
    issued = await auth.authenticate(email=body.email, password=body.password, source=source)
    return _tokens(issued)


@router.post("/refresh", response_model=TokenResponse, responses=_errors)
async def refresh(
    body: RefreshRequest,
    auth: AuthService = Depends(get_auth_service),  # noqa: B008
) -> TokenResponse:
    return _tokens(await auth.refresh(refresh_token=body.refresh_token))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, responses=_errors)
async def logout(
    body: RefreshRequest,
    auth: AuthService = Depends(get_auth_service),  # noqa: B008
) -> Response:
    await auth.logout(refresh_token=body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/password-reset/request",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AcceptedResponse,
    responses=_errors,
)
async def request_password_reset(
    body: EmailRequest,
    auth: AuthService = Depends(get_auth_service),  # noqa: B008
) -> AcceptedResponse:
    await auth.request_password_reset(body.email)
    return AcceptedResponse()


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT, responses=_errors)
async def confirm_password_reset(
    body: PasswordResetConfirmRequest,
    auth: AuthService = Depends(get_auth_service),  # noqa: B008
) -> Response:
    await auth.reset_password(token=body.token, new_password=body.password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=AccountRead, responses=_errors)
async def me(
    session: Session = Depends(get_current_session),  # noqa: B008
    accounts: AccountService = Depends(get_account_service),  # noqa: B008
    db: AsyncSession = Depends(get_session),  # noqa: B008
) -> AccountRead:
    account = await accounts.get_account(actor=session, account_id=session.account_id)
    read = AccountRead.model_validate(account)
    read.google_linked = await has_google_link(db, account.id)
    return read
