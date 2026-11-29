from app.services.model_client import ExtractedFieldDraft, StubModelClient, ground

TEXT = (
    "Dana Levi\n"
    "dana.levi@example.com | +972 50-123-4567\n"
    "github.com/danalevi\n"
    "Skills: Python, SQL, Docker\n"
)


async def test_stub_extracts_grounded_fields_with_confidence_and_spans() -> None:
    drafts = ground(TEXT, await StubModelClient().extract(raw_text=TEXT))
    by_name = {d.name: d for d in drafts}
    assert by_name["full_name"].value == "Dana Levi"
    assert by_name["email"].value == "dana.levi@example.com"
    assert by_name["phone"].value == "+972 50-123-4567"
    assert by_name["profile_url"].value == "github.com/danalevi"
    assert {d.value for d in drafts if d.name.startswith("skill_")} == {"Python", "SQL", "Docker"}
    for draft in drafts:
        assert TEXT[draft.start : draft.end] == draft.value
        assert 0 <= draft.confidence <= 1


async def test_stub_never_takes_a_range_of_years_for_a_phone_number() -> None:
    """Issue #82: "2021-2026" in the experience was extracted as the phone."""
    text = "Rami Haddad\nBackend developer, Acme 2021-2026\nPython, SQL\n"
    drafts = ground(text, await StubModelClient().extract(raw_text=text))
    assert "phone" not in {d.name for d in drafts}

    # A real number after the years is still found, with its own span.
    text = "Rami Haddad\nAcme 2019 - 2021\nrami@example.com, 050-1234567\n"
    drafts = ground(text, await StubModelClient().extract(raw_text=text))
    [phone] = [d for d in drafts if d.name == "phone"]
    assert phone.value == "050-1234567" and text[phone.start : phone.end] == phone.value


async def test_stub_handles_arabic_and_hebrew_text() -> None:
    text = "דנה לוי\nמפתחת Python\nدانة ليفي dana@example.com"
    drafts = ground(text, await StubModelClient().extract(raw_text=text))
    by_name = {d.name: d.value for d in drafts}
    assert by_name["full_name"] == "דנה לוי"
    assert by_name["email"] == "dana@example.com"
    assert "Python" in by_name.values()


def test_ground_drops_fabricated_out_of_range_and_duplicate_fields() -> None:
    text = "Dana Levi, Python developer"
    drafts = [
        ExtractedFieldDraft("full_name", "Dana Levi", 1.5, 0, 9),
        ExtractedFieldDraft("employer", "Google", 0.9, 0, 6),  # span holds other text
        ExtractedFieldDraft("skill_1", "Python", 0.7, 11, 999),  # out of range
        ExtractedFieldDraft("skill_2", "python", 0.7, 11, 17),  # case-insensitive match
        ExtractedFieldDraft("full_name", "Dana", 0.4, 0, 4),  # duplicate name
        ExtractedFieldDraft("empty", " ", 0.4, 9, 10),
    ]
    admitted = ground(text, drafts)
    assert [(d.name, d.value, d.confidence) for d in admitted] == [
        ("full_name", "Dana Levi", 1.0),
        ("skill_2", "python", 0.7),
    ]
