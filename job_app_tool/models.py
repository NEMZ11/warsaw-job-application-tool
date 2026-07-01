from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class CVProfile:
    """Structured information extracted from a user's CV."""

    name: str | None
    email: str | None
    phone: str | None
    skills: list[str]
    job_titles: list[str]
    education: list[str]
    experience: list[str]
    raw_text: str


@dataclass(frozen=True)
class JobListing:
    """Normalized job listing shape shared by all source adapters."""

    source: str
    source_id: str
    title: str
    company: str
    location: str
    url: str
    required_skills: list[str] = field(default_factory=list)
    description: str = ""
    apply_url: str | None = None
    scraped_at: str = field(default_factory=utc_now)


@dataclass(frozen=True)
class MatchResult:
    """Explanation of why a job did or did not match the CV."""

    job: JobListing
    score: int
    matched_skills: list[str]
    matched_titles: list[str]
    matched_keywords: list[str]
    reason: str


class ApplicationStatus(str, Enum):
    PREPARED = "prepared"
    NEEDS_MANUAL_REVIEW = "needs_manual_review"
    SUBMITTED = "submitted"
    SKIPPED_LOW_SCORE = "skipped_low_score"
    BLOCKED_BY_POLICY = "blocked_by_policy"
    FAILED = "failed"


@dataclass(frozen=True)
class ApplicationAttempt:
    """Persistent audit record for a single application attempt."""

    job: JobListing
    score: int
    status: ApplicationStatus
    message: str
    cover_letter: str = ""
    attempted_at: str = field(default_factory=utc_now)
