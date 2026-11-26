"""Sign in with Google: thin routes over GoogleSignInService (google-sign-in, design "API").

The browser binding is an HttpOnly cookie set on ``start`` and read on
``complete``: Google sends the person back to the Frontend's callback page, which
posts the code from the same origin, so the cookie comes with it (6.1). Every
refusal is the same ``google_sign_in_failed`` (7.3, 7.5); Google being down is
``503 google_unavailable`` (7.2).

``/auth/google/fake/authorize`` is the stand-in consent page of the fake
provider; it exists only while ``GOOGLE_PROVIDER=fake``, which startup allows
only in dev.
"""

import hashlib
import html
from typing import Any
from urllib.parse import parse_qs, urlencode

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_current_session,
    get_google_provider,
    get_google_sign_in_service,
    get_optional_session,
)
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.models.account import Account
from app.schemas.auth import TokenResponse
from app.schemas.errors import ErrorResponse
from app.schemas.google_auth import (
    AuthOptions,
    GoogleCompleteRequest,
    GoogleOutcome,
    GoogleRoleRequest,
    GoogleStartRequest,
    GoogleStartResponse,
    SignInMethods,
)
from app.services.auth import IssuedSession
from app.services.auth_provider.google import (
    GoogleIdentity,
    GoogleIdentityProvider,
    redirect_uri,
)
from app.services.auth_provider.google_fake import FakeGoogleProvider
from app.services.errors import AuthenticationRequired, GoogleSignInDisabled
from app.services.google.links import has_google_link
from app.services.google.sign_in import ChooseRole, GoogleSignInService, Linked, Outcome, SignedIn
from app.services.session import Session

router = APIRouter()

BINDING_COOKIE = "hl_google_binding"
# The public API origin routes /api/identity to this service; the cookie is sent
# only to the Google routes.
COOKIE_PATH = "/api/identity/auth/google"
MAX_RETURN_TO = 2048

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 503)
}


def safe_return_to(value: str | None) -> str | None:
    """A same-origin path, or nothing: never a URL that leaves the Platform."""
    if not value or len(value) > MAX_RETURN_TO:
        return None
    if not value.startswith("/") or value.startswith(("//", "/\\")):
        return None
    if any(char in value for char in "\\\r\n\t") or ":" in value.split("?", 1)[0]:
        return None
    return value


def _tokens(issued: IssuedSession) -> TokenResponse:
    return TokenResponse(
        access_token=issued.access_token,
        refresh_token=issued.refresh_token,
        expires_in=issued.expires_in,
    )


def _outcome(result: Outcome) -> GoogleOutcome:
    if isinstance(result, SignedIn):
        return GoogleOutcome(
            outcome="session",
            token=_tokens(result.session),
            new_account=result.new_account,
            return_to=result.return_to,
            name=result.name if result.new_account else None,
        )
    if isinstance(result, ChooseRole):
        return GoogleOutcome(outcome="choose_role", ticket=result.ticket, name=result.name)
    assert isinstance(result, Linked)
    return GoogleOutcome(outcome="linked")


@router.get("/options", response_model=AuthOptions)
async def options(
    google: GoogleIdentityProvider | None = Depends(get_google_provider),  # noqa: B008
) -> AuthOptions:
    return AuthOptions(google=google is not None)


@router.get("/sign-in-methods", response_model=SignInMethods, responses=_errors)
async def sign_in_methods(
    session: Session = Depends(get_current_session),  # noqa: B008
    db: AsyncSession = Depends(get_session),  # noqa: B008
) -> SignInMethods:
    """For the account page; answers whether or not Google_Sign_In is switched on."""
    account = await db.get(Account, session.account_id)
    if account is None:
        raise AuthenticationRequired()
    return SignInMethods(email=account.has_password, google=await has_google_link(db, account.id))


@router.post("/google/start", response_model=GoogleStartResponse, responses=_errors)
async def start(
    body: GoogleStartRequest,
    response: Response,
    session: Session | None = Depends(get_optional_session),  # noqa: B008
    service: GoogleSignInService = Depends(get_google_sign_in_service),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> GoogleStartResponse:
    account_id = None
    if body.intent == "link":
        if session is None:
            raise AuthenticationRequired()
        account_id = session.account_id
    started = await service.start(
        intent=body.intent,
        role=body.role if body.intent == "sign_up" else None,
        return_to=safe_return_to(body.return_to),
        account_id=account_id,
    )
    response.set_cookie(
        BINDING_COOKIE,
        started.attempt.binding,
        max_age=settings.google_attempt_ttl_seconds,
        path=COOKIE_PATH,
        httponly=True,
        secure=settings.app_env != "dev",
        samesite="lax",
    )
    return GoogleStartResponse(authorization_url=started.authorization_url)


@router.post("/google/complete", response_model=GoogleOutcome, responses=_errors)
async def complete(
    body: GoogleCompleteRequest,
    response: Response,
    binding: str | None = Cookie(default=None, alias=BINDING_COOKIE),
    service: GoogleSignInService = Depends(get_google_sign_in_service),  # noqa: B008
) -> GoogleOutcome:
    # The cookie has done its work whatever the outcome.
    response.delete_cookie(BINDING_COOKIE, path=COOKIE_PATH)
    return _outcome(await service.complete(state=body.state, binding=binding, code=body.code))


@router.post("/google/role", response_model=GoogleOutcome, responses=_errors)
async def choose_role(
    body: GoogleRoleRequest,
    service: GoogleSignInService = Depends(get_google_sign_in_service),  # noqa: B008
) -> GoogleOutcome:
    return _outcome(await service.choose_role(ticket=body.ticket, role=body.role))


@router.delete("/google/link", status_code=status.HTTP_204_NO_CONTENT, responses=_errors)
async def unlink(
    session: Session = Depends(get_current_session),  # noqa: B008
    service: GoogleSignInService = Depends(get_google_sign_in_service),  # noqa: B008
) -> Response:
    await service.unlink(account_id=session.account_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- the fake consent page (GOOGLE_PROVIDER=fake only) ---------------------------


def _fake(google: GoogleIdentityProvider | None) -> FakeGoogleProvider:
    if not isinstance(google, FakeGoogleProvider):
        raise GoogleSignInDisabled()
    return google


def fake_subject(email: str) -> str:
    """A stable stand-in for Google's account id, so the same email is the same person."""
    return "fake-" + hashlib.sha256(email.strip().lower().encode()).hexdigest()[:20]


_FAKE_FORM = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fake Google sign-in (local development)</title>
<style>
*{{box-sizing:border-box}}
body{{font-family:system-ui,sans-serif;max-width:28rem;margin:3rem auto;
  padding:0 1rem;color:#1f2937}}
label{{display:block;margin:.75rem 0 .25rem}}
input[type=email],input[type=text]{{width:100%;padding:.5rem}}
button{{margin-top:1rem;margin-inline-end:.5rem;padding:.5rem 1rem}}
p.note{{background:#fef3c7;padding:.5rem .75rem;border-radius:.25rem}}
</style></head><body>
<h1>Fake Google</h1>
<p class="note">Local development only. Nothing here reaches Google.</p>
<form method="post">
{hidden}
<label for="email">Email</label><input id="email" name="email" type="email" required>
<label for="name">Name</label><input id="name" name="name" type="text">
<label><input name="email_verified" type="checkbox" value="true" checked>
  Google verified this email</label>
<button type="submit" name="decision" value="allow">Continue</button>
<button type="submit" name="decision" value="cancel" formnovalidate>Cancel</button>
</form></body></html>"""


def _check_redirect(value: str, settings: Settings) -> None:
    if value != redirect_uri(settings):
        raise GoogleSignInDisabled()  # never redirect anywhere but our own callback


@router.get("/google/fake/authorize", response_class=HTMLResponse, include_in_schema=False)
async def fake_authorize_form(
    state: str,
    nonce: str,
    code_challenge: str,
    redirect_uri: str,
    google: GoogleIdentityProvider | None = Depends(get_google_provider),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> HTMLResponse:
    _fake(google)
    _check_redirect(redirect_uri, settings)
    hidden = "\n".join(
        f'<input type="hidden" name="{name}" value="{html.escape(value, quote=True)}">'
        for name, value in (
            ("state", state),
            ("nonce", nonce),
            ("code_challenge", code_challenge),
            ("redirect_uri", redirect_uri),
        )
    )
    return HTMLResponse(_FAKE_FORM.format(hidden=hidden))


@router.post("/google/fake/authorize", include_in_schema=False)
async def fake_authorize(
    request: Request,
    google: GoogleIdentityProvider | None = Depends(get_google_provider),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> RedirectResponse:
    fake = _fake(google)
    # Parsed by hand: a dev-only form is no reason for a multipart dependency.
    raw = parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)
    form = {key: values[0] for key, values in raw.items()}
    state, target = form.get("state", ""), form.get("redirect_uri", "")
    _check_redirect(target, settings)
    email = form.get("email", "").strip()
    if form.get("decision", "allow") != "allow" or not email:
        query = urlencode({"error": "access_denied", "state": state})
        return RedirectResponse(f"{target}?{query}", status_code=status.HTTP_303_SEE_OTHER)
    identity = GoogleIdentity(
        subject=fake_subject(email),
        email=email,
        email_verified=form.get("email_verified") == "true",
        name=form.get("name", "").strip() or None,
    )
    code = fake.mint_code(
        identity,
        nonce=form.get("nonce", ""),
        code_challenge=form.get("code_challenge", ""),
        redirect_uri=target,
    )
    query = urlencode({"code": code, "state": state})
    return RedirectResponse(f"{target}?{query}", status_code=status.HTTP_303_SEE_OTHER)
