"""Hypothesis strategies shared by the property tests."""

from hypothesis import HealthCheck, settings
from hypothesis import strategies as st

from app.models.enums import Role

_local = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=20)
_domain = st.sampled_from(["hasoub.org", "example.com", "mail.co.il", "test-co.dev"])

emails = st.builds(lambda local, domain: f"{local}@{domain}", _local, _domain)
valid_passwords = st.text(min_size=12, max_size=40).filter(lambda p: p.strip() != "")
self_registration_roles = st.sampled_from([Role.CANDIDATE, Role.REFERRER])
roles = st.sampled_from(Role)


def case_variant(email: str, flips: list[bool]) -> str:
    return "".join(ch.upper() if flips[i % len(flips)] else ch for i, ch in enumerate(email))


# Persistence-spanning properties: 100 examples, each in its own rolled-back
# transaction, sharing the function-scoped engine fixture.
db_property = settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
