"""Session resolution, role checks and the internal key, over a minimal app.

The matching routers arrive in a later task, so these dependencies are mounted on
a small FastAPI app that uses the real ``require_role``, ``require_internal_key``
and error envelope with a fake identity-service (matching-and-scoring 4.1, 4.2).
"""

from collections.abc import AsyncIterator

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_session, require_internal_key, require_role
from app.api.errors import register_error_handlers
from app.clients.identity import HttpIdentityClient
from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.errors import BelowThresholdConfirmation, NotFound, ServiceError
from app.services.session import Role, Session
from tests.fakes import FakeIdentity

INTERNAL_KEY = "test-internal-key"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _build_app(identity: FakeIdentity) -> FastAPI:
    app = FastAPI()
    app.state.identity_client = identity
    register_error_handlers(app)
    app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="postgresql+asyncpg://unused/x", internal_service_key=INTERNAL_KEY
    )

    @app.get("/any")
    async def any_role(session: Session = Depends(get_current_session)) -> dict[str, str]:  # noqa: B008
        return {"account": session.account_identifier, "role": session.role.value}

    @app.get("/candidate-only")
    async def candidate_only(
        session: Session = Depends(require_role(Role.CANDIDATE)),  # noqa: B008
    ) -> dict[str, str]:
        return {"account": session.account_identifier}

    @app.get("/admin-only")
    async def admin_only(
        session: Session = Depends(require_role(Role.HL_ADMIN)),  # noqa: B008
    ) -> dict[str, str]:
        return {"account": session.account_identifier}

    @app.post("/internal/ping", dependencies=[Depends(require_internal_key)], status_code=204)
    async def internal_ping() -> None:
        return None

    @app.get("/below")
    async def below() -> None:
        raise BelowThresholdConfirmation(score=61, band="Possible_Fit")

    @app.get("/missing")
    async def missing() -> None:
        raise NotFound()

    @app.get("/plain")
    async def plain() -> None:
        raise ServiceError("Something specific.", field="query")

    return app


@pytest.fixture
def identity() -> FakeIdentity:
    return FakeIdentity()


@pytest.fixture
async def http(identity: FakeIdentity) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=_build_app(identity))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


# --- 401 before 403 ------------------------------------------------------------


@pytest.mark.parametrize("path", ["/any", "/candidate-only", "/admin-only"])
async def test_no_credentials_is_401_on_every_guarded_route(
    http: AsyncClient, identity: FakeIdentity, path: str
) -> None:
    response = await http.get(path)

    assert response.status_code == 401
    assert response.json() == {
        "error": {"code": "unauthenticated", "message": "Authentication is required."}
    }
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert identity.calls == []  # identity-service is not asked without a token


@pytest.mark.parametrize("path", ["/any", "/candidate-only", "/admin-only"])
async def test_rejected_token_is_401_even_where_the_role_would_be_wrong(
    http: AsyncClient, path: str
) -> None:
    response = await http.get(path, headers=_auth("expired-token"))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


@pytest.mark.parametrize(
    ("path", "token"),
    [
        ("/admin-only", "candidate-token"),
        ("/admin-only", "referrer-token"),
        ("/candidate-only", "admin-token"),
        ("/candidate-only", "referrer-token"),
    ],
)
async def test_authenticated_with_the_wrong_role_is_403(
    http: AsyncClient, path: str, token: str
) -> None:
    response = await http.get(path, headers=_auth(token))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert "WWW-Authenticate" not in response.headers


async def test_permitted_role_reaches_the_route_with_its_session(http: AsyncClient) -> None:
    admin = await http.get("/admin-only", headers=_auth("admin-token"))
    candidate = await http.get("/candidate-only", headers=_auth("candidate-token"))
    anyone = await http.get("/any", headers=_auth("referrer-token"))

    assert (admin.status_code, admin.json()) == (200, {"account": "acc-admin"})
    assert (candidate.status_code, candidate.json()) == (200, {"account": "acc-candidate"})
    assert anyone.json() == {"account": "acc-referrer", "role": "Referrer"}


async def test_unrecognised_role_is_403(http: AsyncClient, identity: FakeIdentity) -> None:
    identity.unknown_role_tokens.add("odd-token")

    for path in ("/any", "/candidate-only", "/admin-only"):
        response = await http.get(path, headers=_auth("odd-token"))
        assert response.status_code == 403, path
        assert response.json()["error"]["code"] == "forbidden"


async def test_identity_unavailable_is_503_without_an_internal_address(
    http: AsyncClient, identity: FakeIdentity
) -> None:
    identity.available = False

    response = await http.get("/admin-only", headers=_auth("admin-token"))

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"
    assert "identity" not in response.text and "http" not in response.text


# --- internal key ---------------------------------------------------------------


async def test_internal_route_accepts_only_the_configured_key(http: AsyncClient) -> None:
    ok = await http.post("/internal/ping", headers={"X-Internal-Key": INTERNAL_KEY})

    assert ok.status_code == 204
    for headers in ({}, {"X-Internal-Key": ""}, {"X-Internal-Key": "dev-internal-key"}):
        refused = await http.post("/internal/ping", headers=headers)
        assert refused.status_code == 401, headers
        assert refused.json()["error"]["code"] == "unauthenticated"


async def test_a_user_token_is_not_an_internal_credential(
    http: AsyncClient, identity: FakeIdentity
) -> None:
    response = await http.post("/internal/ping", headers=_auth("admin-token"))

    assert response.status_code == 401
    assert identity.calls == []  # the internal guard never consults identity-service


# --- envelope --------------------------------------------------------------------


async def test_below_threshold_is_409_with_score_and_band(http: AsyncClient) -> None:
    response = await http.get("/below")

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "below_threshold_confirmation_required"
    assert error["detail"] == {"score": 61, "band": "Possible_Fit"}
    assert "field" not in error


async def test_not_found_and_plain_errors_use_the_same_envelope(http: AsyncClient) -> None:
    missing = await http.get("/missing")
    plain = await http.get("/plain")

    assert missing.status_code == 404
    assert missing.json() == {
        "error": {"code": "not_found", "message": "The requested resource was not found."}
    }
    assert plain.status_code == 400
    assert plain.json() == {
        "error": {"code": "error", "message": "Something specific.", "field": "query"}
    }


# --- wiring ----------------------------------------------------------------------


def test_app_wires_the_identity_client_and_the_error_envelope() -> None:
    # Settings are already cached from the import of app.main in conftest; the
    # cache is left alone so later tests keep building the app the same way.
    app = create_app()

    assert isinstance(app.state.identity_client, HttpIdentityClient)
    assert ServiceError in app.exception_handlers


async def test_existing_parse_contract_keeps_fastapis_default_error_body(
    client: AsyncClient,
) -> None:
    """candidate-service's client is written against these bodies; they must not change."""
    response = await client.post("/parse-jobs", json={})

    assert response.status_code == 422
    assert "detail" in response.json() and "error" not in response.json()
