from __future__ import annotations

import re
from collections import Counter

from .models import CVProfile, JobListing, MatchResult

STOP_WORDS = {
    "and",
    "or",
    "the",
    "with",
    "for",
    "your",
    "you",
    "our",
    "are",
    "will",
    "that",
    "this",
    "from",
    "jest",
    "oraz",
    "dla",
    "praca",
    "pracy",
    "warszawa",
}


def rank_jobs(profile: CVProfile, jobs: list[JobListing]) -> list[MatchResult]:
    """Score and sort jobs from strongest to weakest fit."""

    return sorted((score_job(profile, job) for job in jobs), key=lambda result: result.score, reverse=True)


def score_job(profile: CVProfile, job: JobListing) -> MatchResult:
    """Score a job using explainable overlap between CV and listing content."""

    job_text = " ".join([job.title, job.description, " ".join(job.required_skills)]).lower()
    cv_text = profile.raw_text.lower()

    matched_skills = sorted(
        skill for skill in profile.skills if _contains_term(job_text, skill)
    )
    matched_titles = sorted(
        title for title in profile.job_titles if _contains_term(job.title.lower(), title)
    )
    matched_keywords = _top_keyword_overlap(cv_text, job_text)

    skill_score = min(60, len(matched_skills) * 10)
    title_score = min(20, len(matched_titles) * 20)
    keyword_score = min(15, len(matched_keywords) * 3)
    location_score = 5 if "warsz" in job.location.lower() else 0
    score = skill_score + title_score + keyword_score + location_score

    reason = (
        f"{len(matched_skills)} skill matches, "
        f"{len(matched_titles)} title matches, "
        f"{len(matched_keywords)} keyword matches"
    )

    return MatchResult(
        job=job,
        score=score,
        matched_skills=matched_skills,
        matched_titles=matched_titles,
        matched_keywords=matched_keywords,
        reason=reason,
    )


def _contains_term(text: str, term: str) -> bool:
    return re.search(rf"(?<![\w+#.-]){re.escape(term)}(?![\w+#.-])", text, re.IGNORECASE) is not None


def _top_keyword_overlap(cv_text: str, job_text: str) -> list[str]:
    cv_words = Counter(_important_words(cv_text))
    job_words = Counter(_important_words(job_text))
    overlap = cv_words.keys() & job_words.keys()
    ranked = sorted(overlap, key=lambda word: (job_words[word], cv_words[word], len(word)), reverse=True)
    return ranked[:5]


def _important_words(text: str) -> list[str]:
    words = re.findall(r"[a-zA-ZąćęłńóśźżĄĆĘŁŃÓŚŹŻ0-9][\w.+#/-]{2,}", text.lower())
    return [word for word in words if word not in STOP_WORDS and not word.isdigit()]
