from __future__ import annotations

from .config import Settings
from .models import ApplicationAttempt, ApplicationStatus, CVProfile, MatchResult


class ApplicationService:
    """Prepare or submit applications while enforcing consent and site-policy checks."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def apply(self, profile: CVProfile, match: MatchResult) -> ApplicationAttempt:
        """Apply to a matched job if allowed; otherwise prepare an assisted application."""

        if not self._has_required_profile_data(profile):
            return ApplicationAttempt(
                job=match.job,
                score=match.score,
                status=ApplicationStatus.NEEDS_MANUAL_REVIEW,
                message="Missing required applicant data. Add name, email, and phone before submitting.",
            )

        if not self.settings.auto_apply_enabled:
            return ApplicationAttempt(
                job=match.job,
                score=match.score,
                status=ApplicationStatus.NEEDS_MANUAL_REVIEW,
                message="Auto-apply is disabled. Application package prepared for manual review.",
                cover_letter=self._cover_letter(profile, match),
            )

        if not self._source_permits_automation(match.job.source):
            return ApplicationAttempt(
                job=match.job,
                score=match.score,
                status=ApplicationStatus.PREPARED,
                message="Auto-apply could not submit this job because this source has no approved submit connector yet.",
                cover_letter=self._cover_letter(profile, match),
            )

        return ApplicationAttempt(
            job=match.job,
            score=match.score,
            status=ApplicationStatus.BLOCKED_BY_POLICY,
            message="No configured first-party application API endpoint for this job.",
        )

    @staticmethod
    def _has_required_profile_data(profile: CVProfile) -> bool:
        return bool(profile.name and profile.email and profile.phone)

    @staticmethod
    def _source_permits_automation(source: str) -> bool:
        # None of the included public scraper adapters declare auto-submit support.
        # Add a new adapter with an explicit first-party API integration to enable this.
        return source in set()

    @staticmethod
    def _cover_letter(profile: CVProfile, match: MatchResult) -> str:
        name = profile.name or "Candidate"
        skills = ", ".join(match.matched_skills[:4]) or ", ".join(profile.skills[:4]) or "relevant analytical skills"
        title = match.job.title
        company = match.job.company if match.job.company != "Unknown" else "your team"
        return (
            f"Hello {company},\n\n"
            f"My name is {name}. I am applying for the {title} role in Warsaw. "
            f"My background matches this opening through {skills}, and I am especially interested in building "
            f"practical experience as an early-career candidate.\n\n"
            f"I have attached my CV and would be grateful for the chance to discuss how I can contribute.\n\n"
            f"Best regards,\n{name}"
        )
