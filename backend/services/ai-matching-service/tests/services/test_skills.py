"""SkillNormalizer: aliases, three scripts, whole-word detection (matching-and-scoring 6.1)."""

import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.clients.jobs import load_job_fixture
from app.services.skills import (
    SkillEvidence,
    canonical_skills,
    find_skills,
    fold,
    label,
    normalize,
    normalize_location,
)

DATA = Path(__file__).resolve().parents[2] / "app" / "data"


def _skills(evidence: list[SkillEvidence]) -> list[str]:
    return [item.skill for item in evidence]


# --- normalize -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("term", "canonical"),
    [
        ("Kubernetes", "kubernetes"),
        ("k8s", "kubernetes"),
        ("K8S", "kubernetes"),
        ("كوبرنيتس", "kubernetes"),
        ("קוברנטיס", "kubernetes"),
        ("Python", "python"),
        ("بايثون", "python"),
        ("פייתון", "python"),
        ("node", "node.js"),
        ("NodeJS", "node.js"),
        ("  React.js ", "react"),
        ("postgres", "postgresql"),
        ("golang", "go"),
        ("C++", "c++"),
        ("c#", "c#"),
        ("C", "c"),
    ],
)
def test_aliases_and_three_scripts_normalise_to_one_token(term: str, canonical: str) -> None:
    assert normalize(term) == canonical


@pytest.mark.parametrize("term", ["cobol", "", "   ", "underwater basket weaving", "pythonista"])
def test_unknown_terms_are_not_guessed(term: str) -> None:
    assert normalize(term) is None


def test_diacritics_and_letter_variants_do_not_matter() -> None:
    assert normalize("إكسل") == normalize("اكسل") == "excel"
    assert normalize("تعلّم الآلة") == normalize("تعلم الالة") == "machine learning"
    assert normalize("ג׳אווה") == normalize("ג'אווה") == "java"


@given(st.sampled_from(sorted(canonical_skills())))
def test_every_canonical_token_normalises_to_itself(token: str) -> None:
    assert normalize(token) == token
    assert normalize(token.upper()) == token


@given(st.text(max_size=40))
def test_normalize_is_total_and_only_returns_vocabulary_tokens(term: str) -> None:
    result = normalize(term)

    assert result is None or result in canonical_skills()


@given(st.text(max_size=60))
def test_fold_is_idempotent(text: str) -> None:
    assert fold(fold(text)) == fold(text)


# --- vocabulary ------------------------------------------------------------------


def test_vocabulary_covers_every_skill_of_the_fixture_jobs() -> None:
    for job in load_job_fixture("app/fixtures/jobs.json"):
        for skill in (*job.required_skills, *job.nice_to_have_skills):
            assert normalize(skill) == skill, f"{skill!r} in {job.title!r}"


def test_vocabulary_files_are_well_formed() -> None:
    skills = json.loads((DATA / "skills.json").read_text(encoding="utf-8"))
    cities = json.loads((DATA / "cities.json").read_text(encoding="utf-8"))

    assert set(skills) == {"_comment", "ambiguous", "skills", "labels"}
    assert all(names and set(names) <= {"en", "ar", "he"} for names in skills["labels"].values())
    assert all(set(by_language) == {"en", "ar", "he"} for by_language in skills["skills"].values())
    assert set(skills["ambiguous"]) <= set(skills["skills"])
    assert all(isinstance(aliases, list) for aliases in cities["cities"].values())


def test_no_alias_points_at_two_skills() -> None:
    skills = json.loads((DATA / "skills.json").read_text(encoding="utf-8"))["skills"]
    owner: dict[str, str] = {}

    for canonical, by_language in skills.items():
        for name in (canonical, *(alias for names in by_language.values() for alias in names)):
            key = fold(name)
            assert owner.setdefault(key, canonical) == canonical, f"{name!r} is ambiguous"


# --- whole-word detection ---------------------------------------------------------


def test_c_is_not_found_inside_c_plus_plus_or_c_sharp() -> None:
    assert _skills(find_skills({"skill_1": "C++"}, "")) == ["c++"]
    assert _skills(find_skills({"skill_1": "C#"}, "")) == ["c#"]
    assert _skills(find_skills({"skill_1": "C"}, "")) == ["c"]
    assert _skills(find_skills({"skills": "C, C++, C#"}, "")) == ["c", "c++", "c#"]


@pytest.mark.parametrize(
    "text",
    ["I enjoy javascripting", "postgresqlite", "reactive programming", "gopher", "a mysqldump"],
)
def test_a_skill_inside_a_longer_word_is_not_found(text: str) -> None:
    assert find_skills({}, text) == []


def test_the_longer_skill_wins_where_two_overlap() -> None:
    assert _skills(find_skills({}, "Shipped a React Native app")) == ["react native"]
    assert _skills(find_skills({}, "React and React Native")) == ["react", "react native"]
    assert _skills(find_skills({}, "Tailwind CSS and plain CSS")) == ["tailwind css", "css"]


def test_everyday_words_are_skills_only_where_skills_are_listed() -> None:
    assert find_skills({}, "We go fast and ship with swift decisions") == []
    assert _skills(find_skills({"experience": "we go fast"}, "")) == []
    assert _skills(find_skills({"skill_1": "Go", "skill_2": "Swift"}, "")) == ["go", "swift"]
    # The unambiguous alias counts anywhere.
    assert _skills(find_skills({}, "Wrote services in Golang")) == ["go"]


def test_hebrew_and_arabic_particles_do_not_hide_a_skill() -> None:
    hebrew = find_skills({}, "עבדתי בפייתון ובדוקר על שרת לינוקס")
    arabic = find_skills({}, "عملت بالبايثون وكوبرنيتس على لينكس")

    assert _skills(hebrew) == ["python", "docker", "linux"]
    assert _skills(arabic) == ["python", "kubernetes", "linux"]


def test_mixed_language_text_yields_one_token_per_skill() -> None:
    evidence = find_skills({"summary": "Python developer, מפתחת פייתון, مطورة بايثون"}, "")

    assert _skills(evidence) == ["python"]


# --- evidence ---------------------------------------------------------------------


def test_strength_follows_the_field_the_skill_was_found_in() -> None:
    evidence = find_skills(
        {
            "skill_1": "Docker",
            "key_skills": "Python, SQL",
            "experience_1": "Maintained Docker images",
            "education": "BSc; final project in Python",
            "volunteering": "Taught SQL to school pupils",
        },
        "Also comfortable with Linux.",
    )

    assert [(e.skill, e.source_field, e.strength) for e in evidence] == [
        ("docker", "skill_1", "listed"),
        ("python", "key_skills", "listed"),
        ("sql", "key_skills", "listed"),
        ("docker", "experience_1", "context"),
        ("python", "education", "academic"),
        ("sql", "volunteering", "academic"),
        ("linux", None, "context"),
    ]


def test_snippet_is_taken_from_the_original_text() -> None:
    text = "Deployed services to   Kubernetes (K8s) in production."

    [evidence] = find_skills({"experience": text}, "")

    assert evidence.skill == "kubernetes"
    assert "Kubernetes" in evidence.snippet  # original casing, not the folded form
    assert all(word in text for word in evidence.snippet.split())


def test_one_item_per_skill_and_field_and_empty_values_are_skipped() -> None:
    evidence = find_skills({"experience": "Python, python and PYTHON", "summary": ""}, "")

    assert [(e.skill, e.source_field) for e in evidence] == [("python", "experience")]


def test_find_skills_is_deterministic() -> None:
    fields = {"skill_1": "React", "experience": "Node.js and PostgreSQL with Docker"}

    assert find_skills(fields, "git, linux") == find_skills(fields, "git, linux")


@given(
    st.dictionaries(st.text(max_size=12), st.text(max_size=80), max_size=4), st.text(max_size=80)
)
def test_every_evidence_item_is_a_vocabulary_skill_with_a_real_source(
    fields: dict[str, str], free_text: str
) -> None:
    for item in find_skills(fields, free_text):
        assert item.skill in canonical_skills()
        assert item.source_field is None or item.source_field in fields
        assert item.strength in ("listed", "context", "academic")


# --- locations --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "city"),
    [
        ("Haifa", "haifa"),
        ("haifa, Israel", "haifa"),
        ("חיפה", "haifa"),
        ("حيفا", "haifa"),
        ("Tel-Aviv", "tel aviv"),
        ("תל אביב-יפו", "tel aviv"),
        ("تل أبيب", "tel aviv"),
        ("تل ابيب", "tel aviv"),
        ("الناصرة", "nazareth"),
        ("גרה בנצרת", "nazareth"),
        ("Be'er Sheva", "beer sheva"),
        ("أم الفحم", "umm al-fahm"),
    ],
)
def test_locations_normalise_across_scripts(text: str, city: str) -> None:
    assert normalize_location(text) == city


@pytest.mark.parametrize("text", [None, "", "Mars", "Remote", "Haifaa"])
def test_unknown_locations_are_none(text: str | None) -> None:
    assert normalize_location(text) is None


# --- display labels (skill-gap-insights task 1.3; requirements 3.3, 3.4, 3.5) -------


def _labels_data() -> dict[str, dict[str, str]]:
    labels: dict[str, dict[str, str]] = json.loads(
        (DATA / "skills.json").read_text(encoding="utf-8")
    )["labels"]
    return labels


def test_every_canonical_skill_has_an_english_label() -> None:
    labels = _labels_data()

    assert {fold(token) for token in labels} == set(canonical_skills())
    assert all(names.get("en") for names in labels.values())


@pytest.mark.parametrize(
    ("token", "lang", "expected"),
    [
        ("python", "en", "Python"),
        ("postgresql", "ar", "PostgreSQL"),  # product names stay in Latin letters
        ("kubernetes", "he", "Kubernetes"),
        ("machine learning", "ar", "تعلم الآلة"),
        ("machine learning", "he", "למידת מכונה"),
        ("data analysis", "en", "Data analysis"),
        ("gcp", "en", "Google Cloud"),
    ],
)
def test_label_in_each_language(token: str, lang: str, expected: str) -> None:
    assert label(token, lang) == expected


def test_a_language_without_a_name_falls_back_to_english() -> None:
    assert label("docker", "ar") == "Docker"
    assert label("docker", "fr") == "Docker"


@pytest.mark.parametrize("name", ["salesforce", "SAP S/4HANA", "تسويق رقمي", ""])
def test_an_unknown_skill_is_shown_exactly_as_written(name: str) -> None:
    for lang in ("en", "ar", "he"):
        assert label(name, lang) == name


def test_every_label_names_its_own_skill_and_no_other() -> None:
    # A label read back as a skill name points to the same canonical skill, so a
    # display name can never be mistaken for a different skill.
    for token, names in _labels_data().items():
        for name in names.values():
            assert normalize(name) == fold(token), (token, name)


def test_labels_are_not_matching_aliases() -> None:
    # Matching reads only "skills" and "ambiguous"; adding labels changed no alias.
    raw = json.loads((DATA / "skills.json").read_text(encoding="utf-8"))
    aliases = {fold(token) for token in raw["skills"]} | {
        fold(name)
        for by_language in raw["skills"].values()
        for names in by_language.values()
        for name in names
    }
    label_only = {
        fold(name) for names in raw["labels"].values() for name in names.values()
    } - aliases
    for name in label_only:
        # A label that is not an alias resolves only because it folds to its token.
        assert name in canonical_skills(), name
