from __future__ import annotations

import hashlib

import httpx
from bs4 import BeautifulSoup

from ..models import JobListing
from .base import JobSource, SourceError, absolute_url, clean_text


class NoFluffJobsSource(JobSource):
    """Scraper for public Warsaw listings on No Fluff Jobs."""

    name = "nofluffjobs"
    start_url = "https://nofluffjobs.com/warszawa"

    async def fetch(self, client: httpx.AsyncClient, limit: int) -> list[JobListing]:
        try:
            response = await client.get(self.start_url)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise SourceError(f"No Fluff Jobs fetch failed: {exc}") from exc

        soup = BeautifulSoup(response.text, "html.parser")
        jobs = self._from_listing_text(soup)
        if jobs:
            return _dedupe(jobs)[:limit]

        jobs: list[JobListing] = []
        for anchor in soup.select("a[href*='/job/'], a[href*='/pl/job/']"):
            text = clean_text(anchor.get_text(" "))
            if len(text) < 12:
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

    def _from_listing_text(self, soup: BeautifulSoup) -> list[JobListing]:
        lines = [clean_text(line) for line in soup.stripped_strings if clean_text(line)]
        jobs: list[JobListing] = []
        index = 0
        while index < len(lines) - 8 and len(jobs) < 100:
            title = lines[index]
            if not _looks_like_title_marker(lines, index):
                index += 1
                continue

            location_index = _find_location_index(lines, index + 2, max_index=min(index + 18, len(lines)))
            if location_index is None or location_index - index < 3:
                index += 1
                continue

            company = lines[location_index - 1]
            location = lines[location_index]
            details = lines[index + 2 : location_index - 1]
            description = " ".join([title, company, location, *details])
            jobs.append(
                JobListing(
                    source=self.name,
                    source_id=_stable_id(f"{company}|{title}|{location}"),
                    title=title[:140],
                    company=company,
                    location=location,
                    url=self.start_url,
                    description=description,
                    apply_url=self.start_url,
                    required_skills=_skills_from_text(description),
                )
            )
            index = location_index + 1
        return jobs

    def _fallback_from_visible_text(self, soup: BeautifulSoup) -> list[JobListing]:
        text = clean_text(soup.get_text(" "))
        chunks = [chunk.strip() for chunk in text.split("】") if "Warsz" in chunk or "Warsaw" in chunk]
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


def _looks_like_title_marker(lines: list[str], index: int) -> bool:
    title = lines[index]
    if len(title) < 8 or title in {"Sortowanie:", "trafność", "Zapisz wyszukiwanie"}:
        return False
    if index + 1 >= len(lines):
        return False
    return lines[index + 1] in {"NOWA", "Sprawdź wynagrodzenie", "Check salary"}


def _find_location_index(lines: list[str], start: int, max_index: int) -> int | None:
    for index in range(start, max_index):
        if lines[index] in {"Warszawa", "Warsaw"}:
            return index
    return None


def _dedupe(jobs: list[JobListing]) -> list[JobListing]:
    unique: list[JobListing] = []
    seen: set[str] = set()
    for job in jobs:
        if job.source_id not in seen:
            unique.append(job)
            seen.add(job.source_id)
    return unique
