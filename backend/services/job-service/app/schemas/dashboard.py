"""Admin dashboard response schemas owned by job-service
(admin-dashboard-and-analytics, "Data Models").

HL_Admin only. Job facts and counts only: no application link, Referrer contact,
candidate or note (7.4).
"""

import uuid
from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel

from app.models.enums import JobSource, JobStatus

JobAttentionRule = Literal["job_no_interest", "job_expiring"]


class JobsSort(StrEnum):
    EXPIRY = "expiry"  # soonest first
    INTERESTED = "interested"  # most first
    SUBMITTED = "submitted"  # most first


class JobAttentionItem(BaseModel):
    job_id: uuid.UUID
    title: str
    company_name: str
    rule: JobAttentionRule
    days: int  # age for job_no_interest, days left for job_expiring


class JobsOverviewRow(BaseModel):
    job_id: uuid.UUID
    title: str
    company_name: str
    source: JobSource
    status: JobStatus
    expired: bool
    posted_by_name: str | None  # Referrer name; None for HL_Posted or when unavailable
    expiry_date: date
    interested: int | None
    submitted: int | None


class JobsOverview(BaseModel):
    rows: list[JobsOverviewRow]
    counts_available: bool


class ReferralJobRank(BaseModel):
    job_id: uuid.UUID
    title: str
    company_name: str
    submitted: int
