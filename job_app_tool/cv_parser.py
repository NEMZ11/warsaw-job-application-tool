from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from .models import CVProfile

MAX_CV_BYTES = 8 * 1024 * 1024
SUPPORTED_EXTENSIONS = {".pdf", ".docx"}

KNOWN_SKILLS = {
    "python",
    "java",
    "javascript",
    "typescript",
    "react",
    "angular",
    "vue",
    "node.js",
    "node",
    "fastapi",
    "django",
    "flask",
    "sql",
    "postgresql",
    "mysql",
    "mongodb",
    "aws",
    "azure",
    "gcp",
    "docker",
    "kubernetes",
    "terraform",
    "linux",
    "git",
    "ci/cd",
    "machine learning",
    "data science",
    "pandas",
    "spark",
    "airflow",
    "rest",
    "graphql",
    "api",
    "selenium",
    "cypress",
    "playwright",
    "salesforce",
    "sap",
    "excel",
    "power bi",
    "tableau",
}

TITLE_KEYWORDS = {
    "software engineer",
    "backend developer",
    "frontend developer",
    "full stack developer",
    "data analyst",
    "data engineer",
    "devops engineer",
    "qa engineer",
    "product manager",
    "project manager",
    "business analyst",
    "account manager",
    "customer support",
    "marketing specialist",
}

EDUCATION_PATTERNS = (
    "university",
    "bachelor",
    "master",
    "engineer",
    "msc",
    "bsc",
    "degree",
    "politechnika",
    "uniwersytet",
)


class CVParseError(ValueError):
    """Raised when an uploaded CV cannot be validated or parsed."""


def parse_cv(path: Path) -> CVProfile:
    """Validate and parse a PDF or DOCX CV without sending it to external services."""

    _validate_cv_path(path)
    text = _extract_text(path)
    if len(text.strip()) < 80:
        raise CVParseError("The CV text is too short to extract reliable profile data.")

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    lowered = text.lower()
    skills = sorted(skill for skill in KNOWN_SKILLS if _contains_term(lowered, skill))
    titles = sorted(title for title in TITLE_KEYWORDS if _contains_term(lowered, title))
    education = [line for line in lines if any(token in line.lower() for token in EDUCATION_PATTERNS)][:8]
    experience = _extract_experience_lines(lines)

    return CVProfile(
        name=_guess_name(lines),
        email=_first_match(r"[\w.+-]+@[\w-]+\.[\w.-]+", text),
        phone=_first_match(r"(?:\+\d{1,3}[\s-]?)?(?:\(?\d{2,3}\)?[\s-]?){2,5}\d{2,4}", text),
        skills=skills,
        job_titles=titles,
        education=education,
        experience=experience,
        raw_text=text,
    )


def _validate_cv_path(path: Path) -> None:
    if not path.exists() or not path.is_file():
        raise CVParseError("CV file does not exist.")
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise CVParseError("Only PDF and DOCX CV files are supported.")
    if path.stat().st_size > MAX_CV_BYTES:
        raise CVParseError("CV file is too large. Maximum size is 8 MB.")


def _extract_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        return _extract_pdf_text(path)
    if path.suffix.lower() == ".docx":
        return _extract_docx_text(path)
    raise CVParseError("Unsupported CV file type.")


def _extract_pdf_text(path: Path) -> str:
    try:
        reader = PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception as exc:
        raise CVParseError(f"Could not read PDF CV: {exc}") from exc


def _extract_docx_text(path: Path) -> str:
    try:
        document = Document(str(path))
        return "\n".join(paragraph.text for paragraph in document.paragraphs)
    except Exception as exc:
        raise CVParseError(f"Could not read DOCX CV: {exc}") from exc


def _contains_term(text: str, term: str) -> bool:
    return re.search(rf"(?<![\w+#.-]){re.escape(term)}(?![\w+#.-])", text, re.IGNORECASE) is not None


def _first_match(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text)
    return match.group(0).strip() if match else None


def _guess_name(lines: list[str]) -> str | None:
    for line in lines[:8]:
        if "@" in line or len(line) > 60:
            continue
        words = line.split()
        if 2 <= len(words) <= 4 and all(word[:1].isupper() for word in words if word[:1].isalpha()):
            return line
    return None


def _extract_experience_lines(lines: list[str]) -> list[str]:
    markers = ("experience", "employment", "work history", "doświadczenie", "praca")
    selected: list[str] = []
    for line in lines:
        lowered = line.lower()
        if any(marker in lowered for marker in markers) or re.search(r"\b(20\d{2}|19\d{2})\b", line):
            selected.append(line)
    return selected[:12]
