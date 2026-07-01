from __future__ import annotations

import hashlib

import httpx
from bs4 import BeautifulSoup

from ..models import JobListing
from .base import JobSource, SourceError, absolute_url, clean_text


class PracujSource(JobSource):
    """Scraper for public Warsaw listings on Pracuj.pl."""

    name = "pracuj"
    start_url = "https://www.pracuj.pl/praca/warszawa;wp"

    async def fetch(self, client: httpx.AsyncClient, limit: int) -> list[JobListing]:
        try:
            response = await client.get(self.start_url)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise SourceError(f"Pracuj.pl fetch failed: {exc}") from exc

        soup = BeautifulSoup(response.text, "html.parser")
        jobs: list[JobListing] = []
        for anchor in soup.select("a[href*='/praca/']"):
            text = clean_text(anchor.get_text(" "))
            if len(text) < 12 or "praca" == text.lower():
                continue
            url = absolute_url(self.start_url, anchor.get("href"))
            jobs.append(
                JobListing(
                    source=self.name,
                    source_id=_stable_id(url),
                    title=text[:140],
                    company="Unknown",
                    location="Warszawa",
                    url=url,
                    description=text,
                    apply_url=url,
                    required_skills=_skills_from_text(text),
                )
            )

        if not jobs:
            jobs = self._fallback_from_visible_text(soup)
        return _dedupe(jobs)[:limit]

    def _fallback_from_visible_text(self, soup: BeautifulSoup) -> list[JobListing]:
        text = clean_text(soup.get_text(" "))
        chunks = [chunk.strip() for chunk in text.split("Image:") if "Warsz" in chunk]
        jobs: list[JobListing] = []
        for chunk in chunks[:50]:
            if len(chunk) < 20:
                continue
            jobs.append(
                JobListing(
                    source=self.name,
                    source_id=_stable_id(chunk),
                    title=chunk[:140],
                    company="Unknown",
                    location="Warszawa",
                    url=self.start_url,
                    description=chunk,
                    apply_url=self.start_url,
                    required_skills=_skills_from_text(chunk),
                )
            )
        return jobs


def _skills_from_text(text: str) -> list[str]:
    common = ["Python", "Java", "JavaScript", "TypeScript", "React", "AWS", "SQL", "Docker", "Kubernetes", "SAP"]
    lowered = text.lower()
    return sorted(skill for skill in common if skill.lower() in lowered)


def _stable_id(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def _dedupe(jobs: list[JobListing]) -> list[JobListing]:
    unique: list[JobListing] = []
    seen: set[str] = set()
    for job in jobs:
        if job.source_id not in seen:
            unique.append(job)
            seen.add(job.source_id)
    return unique
