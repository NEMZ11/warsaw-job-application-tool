import asyncio
import unittest
from pathlib import Path

from job_app_tool.application import ApplicationService
from job_app_tool.config import Settings
from job_app_tool.matching import score_job
from job_app_tool.models import ApplicationStatus, CVProfile, JobListing


class MatchingTests(unittest.TestCase):
    def test_scores_skill_title_keyword_and_location_overlap(self) -> None:
        profile = CVProfile(
            name="Ada Kowalska",
            email="ada@example.com",
            phone="+48 123 456 789",
            skills=["python", "sql", "docker"],
            job_titles=["data engineer"],
            education=[],
            experience=[],
            raw_text="Data Engineer with Python SQL Docker pipelines Airflow analytics",
        )
        job = JobListing(
            source="test",
            source_id="1",
            title="Data Engineer",
            company="Example",
            location="Warszawa",
            url="https://example.com/job",
            required_skills=["Python", "SQL"],
            description="Build Python and SQL analytics pipelines with Docker and Airflow.",
        )

        result = score_job(profile, job)

        self.assertGreaterEqual(result.score, 55)
        self.assertEqual(result.matched_titles, ["data engineer"])
        self.assertIn("python", result.matched_skills)
        self.assertIn("sql", result.matched_skills)


class ApplicationServiceTests(unittest.TestCase):
    def test_auto_apply_disabled_prepares_manual_review(self) -> None:
        settings = Settings(
            database_path=Path("data/test.sqlite3"),
            upload_dir=Path("data/uploads"),
            match_threshold=60,
            auto_apply_enabled=False,
            request_timeout_seconds=10,
            user_agent="test",
        )
        service = ApplicationService(settings)
        profile = CVProfile(
            name="Ada Kowalska",
            email="ada@example.com",
            phone="+48 123 456 789",
            skills=["python"],
            job_titles=["software engineer"],
            education=[],
            experience=[],
            raw_text="Python software engineer",
        )
        match = score_job(
            profile,
            JobListing(
                source="justjoinit",
                source_id="1",
                title="Software Engineer",
                company="Example",
                location="Warszawa",
                url="https://example.com/job",
                description="Python role",
            ),
        )

        attempt = asyncio.run(service.apply(profile, match))

        self.assertEqual(attempt.status, ApplicationStatus.NEEDS_MANUAL_REVIEW)
        self.assertIn("disabled", attempt.message.lower())


if __name__ == "__main__":
    unittest.main()
