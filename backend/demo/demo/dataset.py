"""The Demo_Dataset (12.5-12.7): fictional people at example.org addresses.

Two names are in Arabic script and two in Hebrew script. Addresses use the
domain reserved for documentation; every account shares DEMO_PASSWORD.
"""

from dataclasses import dataclass
from typing import Literal

ADMIN_EMAIL = "demo.admin@example.org"
EMAIL_PREFIX = "demo."
EMAIL_DOMAIN = "@example.org"

LifecycleTarget = Literal[
    "Registered", "Under_Review", "One_on_One_Scheduled", "Approved_Active", "Declined"
]


@dataclass(frozen=True)
class DemoCandidate:
    email: str
    full_name: str
    location: str
    years: int
    title: str
    target: LifecycleTarget
    # Shown on the profile; where the matcher reads skills used in context, not just listed.
    summary: str | None = None


@dataclass(frozen=True)
class DemoReferrer:
    email: str
    full_name: str
    company: str
    job_title: str
    approved: bool


CANDIDATES = (
    DemoCandidate(
        "demo.candidate.1@example.org", "سارة حداد", "Haifa", 2, "Frontend developer", "Registered"
    ),
    DemoCandidate(
        "demo.candidate.2@example.org", "נועה לוי", "Tel Aviv", 1, "QA engineer", "Registered"
    ),
    DemoCandidate(
        "demo.candidate.3@example.org", "Omar Khalil", "Nazareth", 4, "Data analyst", "Under_Review"
    ),
    DemoCandidate(
        "demo.candidate.4@example.org",
        "יונתן כהן",
        "Jerusalem",
        3,
        "Backend developer",
        "One_on_One_Scheduled",
    ),
    DemoCandidate(
        "demo.candidate.5@example.org",
        "لينا منصور",
        "Haifa",
        5,
        "Backend engineer",
        "Approved_Active",
    ),
    DemoCandidate(
        "demo.candidate.6@example.org", "Daniel Mor", "Beersheba", 2, "DevOps engineer", "Declined"
    ),
    DemoCandidate(
        "demo.candidate.7@example.org",
        "ريم خوري",
        "Haifa",
        6,
        "Backend engineer",
        "Approved_Active",
        summary=(
            "Backend engineer who builds REST APIs in Python and FastAPI on PostgreSQL, "
            "ships them with Docker and builds React front ends."
        ),
    ),
)

# The Approved_Active candidate with a confirmed CV, applications and a thread.
ACTIVE = CANDIDATES[4]

# An Approved_Active candidate whose profile shows the HL job's skills in context, so her
# match with it is high (a Recommended band), next to the Possible fit of the first one.
STRONG = CANDIDATES[6]

REFERRERS = (
    DemoReferrer(
        "demo.referrer.1@example.org", "Rami Saleh", "Example Cloud Ltd", "Staff Engineer", True
    ),
    DemoReferrer(
        "demo.referrer.2@example.org", "Tamar Golan", "Sample Systems", "Engineering Manager", False
    ),
)

HL_JOB_TITLE = "Backend Engineer (Python) - demo"
REFERRAL_JOB_TITLE = "Platform Engineer - demo referral"
# The demo CV shows every skill of the HL job. The referral job also asks for
# skills it does not show, so Skill_Insights has gaps to show (skill-gap-insights).
HL_JOB_SKILLS = (("Python", "FastAPI", "PostgreSQL"), ("Docker", "React"))
REFERRAL_JOB_SKILLS = (("Python", "Kubernetes", "AWS"), ("Docker", "Terraform"))


@dataclass(frozen=True)
class DemoCourseLink:
    skill: str
    title: str
    url: str


# Example HasoubLabs courses for two of those gaps, on the documentation domain.
COURSE_LINKS = (
    DemoCourseLink(
        "kubernetes",
        "Kubernetes basics (demo workshop)",
        "https://courses.example.org/kubernetes-basics",
    ),
    DemoCourseLink(
        "aws",
        "AWS for developers (demo course)",
        "https://courses.example.org/aws-for-developers",
    ),
)
THREAD_SUBJECT = "Welcome to Hasoub Talent Bridge"
DECLINE_MESSAGE = (
    "Thank you for registering. We cannot offer a place right now; you may register "
    "again after the cooling period."
)

ALL_EMAILS = (
    ADMIN_EMAIL,
    *(candidate.email for candidate in CANDIDATES),
    *(referrer.email for referrer in REFERRERS),
)


def is_demo_email(email: str) -> bool:
    lowered = email.lower()
    return lowered.startswith(EMAIL_PREFIX) and lowered.endswith(EMAIL_DOMAIN)
