from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """Runtime settings read once at application startup."""

    database_path: Path
    upload_dir: Path
    match_threshold: int
    auto_apply_enabled: bool
    request_timeout_seconds: float
    user_agent: str


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def load_settings() -> Settings:
    base_dir = Path.cwd()
    return Settings(
        database_path=Path(os.getenv("DATABASE_PATH", base_dir / "data" / "job_applications.sqlite3")),
        upload_dir=Path(os.getenv("UPLOAD_DIR", base_dir / "data" / "uploads")),
        match_threshold=int(os.getenv("MATCH_THRESHOLD", "25")),
        auto_apply_enabled=_as_bool(os.getenv("AUTO_APPLY_ENABLED"), True),
        request_timeout_seconds=float(os.getenv("REQUEST_TIMEOUT_SECONDS", "20")),
        user_agent=os.getenv(
            "JOB_TOOL_USER_AGENT",
            "WarsawJobApplicationTool/1.0 (+local personal job search; respectful scraping)",
        ),
    )
