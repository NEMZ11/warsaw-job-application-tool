from __future__ import annotations

import hashlib

import httpx
from bs4 import BeautifulSoup

from ..models import JobListing
from .base import JobSource, SourceError, absolute_url, clean_text


class JustJoinItSource(JobSource):
    """Scraper for public Warsaw listings on Just Join IT."""

    name = "justjoinit"
    start_url = "https://justjoin.it/job-offers/warszawa"

    async def fetch(self, client: httpx.AsyncClient, limit: int) -> list[JobListing]:
        try:
            response = await client.get(self.start_url)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise SourceError(f"Just Join IT fetch failed: {exc}") from exc

        soup = BeautifulSoup(response.text, "html.parser")
        jobs = self._from_listing_text(soup) or self._from_json_ld(soup)
        return jobs[:limit]

    def _from_json_ld(self, soup: BeautifulSoup) -> list[JobListing]:
        jobs: list[JobListing] = []
        for anchor in soup.select("a[href*='/job-offer']"):
            title = clean_text(anchor.get_text(" "))
            if len(title) < 8:
                continue
            url = absolute_url(self.start_url, anchor.get("href"))
            jobs.append(
                JobListing(
                    source=self.name,
                    source_id=_stable_id(url),
                    title=title[:140],
                    company="Unknown",
                    location="Warszawa",
                    url=url,
                    description=title,
                    apply_url=url,
                    required_skills=_skills_from_text(title),
                )
            )
        return _dedupe(jobs)

    def _from_listing_text(self, soup: BeautifulSoup) -> list[JobListing]:
        lines = [clean_text(line) for line in soup.stripped_strings if clean_text(line)]
        jobs: list[JobListing] = []
        try:
            start = next(index for index, line in enumerate(lines) if line.startswith("Job offers"))
        except StopIteration:
            return jobs

        index = start + 1
        while index < len(lines) - 8 and len(jobs) < 100:
            company = lines[index]
            location = lines[index + 1]
            title_index = index + 2
            while title_index < min(index + 8, len(lines)) and lines[title_index] in {", +1", ", +2", ", +3", ", +4", "Location", "Locations", "Remote", "Hybrid", "Office"}:
                title_index += 1
            title = lines[title_index] if title_index < len(lines) else ""
            if not _looks_like_listing(company, location, title):
                index += 1
                continue

            details: list[str] = []
            cursor = title_index + 1
            while cursor < len(lines) and len(details) < 16:
                token = lines[cursor]
                if token in {"New"} or token.endswith("d left") or token in {"Senior", "Mid", "Junior", "Intern", "B2B", "Permanent"}:
                    cursor += 1
                    continue
                if cursor + 1 < len(lines) and ("Warsz" in lines[cursor + 1] or lines[cursor + 1] in {"Poland (Remote)", "Remote"}):
                    break
                details.append(token)
                cursor += 1

            description = " ".join([company, location, title, *details])
            jobs.append(
                JobListing(
                    source=self.name,
                    source_id=_stable_id(f"{company}|{title}|{location}"),
                    title=title,
                    company=company,
                    location=location,
                    url=self.start_url,
                    description=description,
                    apply_url=self.start_url,
                    required_skills=_skills_from_text(description),
                )
            )
            index = max(cursor, title_index + 1)
        return _dedupe(jobs)


def _skills_from_text(text: str) -> list[str]:
    common = ["Python", "Java", "JavaScript", "TypeScript", "React", "AWS", "SQL", "Docker", "Kubernetes"]
    lowered = text.lower()
    return sorted(skill for skill in common if skill.lower() in lowered)


def _stable_id(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def _looks_like_listing(company: str, location: str, title: str) -> bool:
    if len(company) < 2 or len(title) < 8:
        return False
    if company in {"Sort by:", "Default", "Map"}:
        return False
    return "Warsz" in location or location in {"Poland (Remote)", "Remote"}


def _dedupe(jobs: list[JobListing]) -> list[JobListing]:
    seen: set[str] = set()
    unique: list[JobListing] = []
    for job in jobs:
        if job.source_id in seen:
            continue
        seen.add(job.source_id)
        unique.append(job)
    return unique
