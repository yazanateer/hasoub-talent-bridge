from hypothesis import given, settings
from hypothesis import strategies as st

from app.models.enums import ROLE_GROUP_MAP, Role


def test_role_is_exactly_the_three_platform_roles() -> None:
    assert {role.value for role in Role} == {"HL_Admin", "Candidate", "Referrer"}


# Feature: auth-and-roles, Property 14: Every account has exactly one valid role
@settings(max_examples=100)
@given(st.text())
def test_only_the_three_role_values_parse(value: str) -> None:
    valid = value in {"HL_Admin", "Candidate", "Referrer"}
    try:
        Role(value)
    except ValueError:
        assert not valid
    else:
        assert valid


# Feature: auth-and-roles, Property 20: Role-to-group mapping is a bijection
@settings(max_examples=100)
@given(st.sampled_from(Role))
def test_role_group_map_is_a_bijection(role: Role) -> None:
    group_to_role = {group: r for r, group in ROLE_GROUP_MAP.items()}
    assert len(group_to_role) == len(ROLE_GROUP_MAP) == len(Role)
    assert group_to_role[ROLE_GROUP_MAP[role]] == role
