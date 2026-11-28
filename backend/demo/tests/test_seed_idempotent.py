"""Every ensure_* step called twice creates nothing the second time (12.14)."""

import pytest

from demo import seed as seed_module
from demo.client import Services, StepFailed
from demo.config import load_config
from demo.dataset import ADMIN_EMAIL, CANDIDATES, REFERRERS
from tests.fake_services import World, handler


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    world = World()

    def fake_seed_admin(_: object) -> None:
        world.add_account(ADMIN_EMAIL, "HL_Admin")

    monkeypatch.setattr(seed_module, "run_seed_admin", fake_seed_admin)
    return world


def _services(world: World) -> Services:
    config = load_config({"DEMO_PASSWORD": world.password, "DEMO_WAIT_SECONDS": "1"})
    return Services(config, transport=handler(world))


def test_seed_twice_creates_the_dataset_once(world: World) -> None:
    services = _services(world)
    first = seed_module.seed(services, services.config, sleep=lambda _: None)
    assert first.created > 0
    snapshot = (
        len(world.accounts),
        len(world.records),
        len(world.jobs),
        len(world.applications),
        len(world.threads),
    )
    assert snapshot == (1 + len(CANDIDATES) + len(REFERRERS), len(CANDIDATES), 2, 2, 1)
    states = sorted(r["lifecycle_state"] for r in world.records.values())
    assert states == sorted(c.target for c in CANDIDATES)
    assert {p["approval_state"] for p in world.profiles.values()} == {
        "Approved",
        "Pending_Approval",
    }
    assert sorted(a["status"] for a in world.applications.values()) == ["Interested", "Submitted"]
    # Two course links, for skills the referral job asks for and the demo CV lacks.
    assert sorted(link["skill"] for link in world.course_links) == ["aws", "kubernetes"]
    referral = next(j for j in world.jobs.values() if "referral" in j["title"])
    assert {"Kubernetes", "AWS"} <= set(referral["required_skills"])
    assert "Community insights:" in " ".join(first.lines)

    world.creates.clear()
    second = seed_module.seed(services, services.config, sleep=lambda _: None)
    assert second.created == 0
    assert world.creates == []
    assert snapshot == (
        len(world.accounts),
        len(world.records),
        len(world.jobs),
        len(world.applications),
        len(world.threads),
    )
    assert len(world.course_links) == 2


def test_dataset_uses_documentation_addresses_and_three_scripts() -> None:
    from demo.dataset import ALL_EMAILS

    assert all(email.endswith("@example.org") for email in ALL_EMAILS)
    names = [c.full_name for c in CANDIDATES]
    arabic = [n for n in names if any("؀" <= ch <= "ۿ" for ch in n)]
    hebrew = [n for n in names if any("֐" <= ch <= "׿" for ch in n)]
    assert len(arabic) >= 1 and len(hebrew) >= 1
    targets = {c.target for c in CANDIDATES}
    assert targets >= {
        "Registered",
        "Under_Review",
        "One_on_One_Scheduled",
        "Approved_Active",
        "Declined",
    }


def test_the_strong_candidate_is_approved_and_shows_the_hl_jobs_skills_in_context() -> None:
    """A Recommended band needs skills used in context, not only a skills list."""
    from demo.dataset import STRONG

    assert STRONG.target == "Approved_Active"
    assert STRONG.summary is not None
    for skill in ("Python", "FastAPI", "PostgreSQL"):  # the HL demo job's required skills
        assert skill in STRONG.summary


def test_seed_asks_for_a_recompute_once_then_names_the_missing_refresh(world: World) -> None:
    world.insights_computed = False
    services = _services(world)

    with pytest.raises(StepFailed, match="community insights were not computed"):
        seed_module.seed(services, services.config, sleep=lambda _: None)

    recomputes = [c for c in world.creates if c.endswith("/ranking/recompute")]
    assert len(recomputes) == 1
