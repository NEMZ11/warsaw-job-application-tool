from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .models import ApplicationAttempt, CVProfile, JobListing, MatchResult


class Storage:
    """SQLite persistence for local auditability and privacy."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        os.makedirs(self.database_path.parent, exist_ok=True)
        self._init_schema()

    def save_profile(self, profile: CVProfile) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM cv_profiles")
            conn.execute(
                """
                INSERT INTO cv_profiles (id, data)
                VALUES (1, ?)
                """,
                (json.dumps(asdict(profile), ensure_ascii=False),),
            )

    def load_profile(self) -> CVProfile | None:
        with self._connect() as conn:
            row = conn.execute("SELECT data FROM cv_profiles WHERE id = 1").fetchone()
        if not row:
            return None
        data = json.loads(row["data"])
        return CVProfile(**data)

    def save_jobs(self, jobs: list[JobListing]) -> None:
        with self._connect() as conn:
            for job in jobs:
                conn.execute(
                    """
                    INSERT INTO jobs (source, source_id, data)
                    VALUES (?, ?, ?)
                    ON CONFLICT(source, source_id) DO UPDATE SET data = excluded.data
                    """,
                    (job.source, job.source_id, json.dumps(asdict(job), ensure_ascii=False)),
                )

    def load_jobs(self) -> list[JobListing]:
        with self._connect() as conn:
            rows = conn.execute("SELECT data FROM jobs ORDER BY id DESC").fetchall()
        return [JobListing(**json.loads(row["data"])) for row in rows]

    def save_matches(self, matches: list[MatchResult]) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM matches")
            for match in matches:
                conn.execute(
                    """
                    INSERT INTO matches (source, source_id, score, data)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        match.job.source,
                        match.job.source_id,
                        match.score,
                        json.dumps(_match_to_dict(match), ensure_ascii=False),
                    ),
                )

    def load_matches(self) -> list[MatchResult]:
        with self._connect() as conn:
            rows = conn.execute("SELECT data FROM matches ORDER BY score DESC").fetchall()
        return [_match_from_dict(json.loads(row["data"])) for row in rows]

    def save_application_attempt(self, attempt: ApplicationAttempt) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO applications (source, source_id, status, attempted_at, data)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    attempt.job.source,
                    attempt.job.source_id,
                    attempt.status.value,
                    attempt.attempted_at,
                    json.dumps(_attempt_to_dict(attempt), ensure_ascii=False),
                ),
            )

    def load_application_attempts(self) -> list[ApplicationAttempt]:
        with self._connect() as conn:
            rows = conn.execute("SELECT data FROM applications ORDER BY id DESC").fetchall()
        return [_attempt_from_dict(json.loads(row["data"])) for row in rows]

    def find_job(self, source: str, source_id: str) -> JobListing | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT data FROM jobs WHERE source = ? AND source_id = ?",
                (source, source_id),
            ).fetchone()
        return JobListing(**json.loads(row["data"])) if row else None

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS cv_profiles (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    data TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    data TEXT NOT NULL,
                    UNIQUE(source, source_id)
                );

                CREATE TABLE IF NOT EXISTS matches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    score INTEGER NOT NULL,
                    data TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS applications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempted_at TEXT NOT NULL,
                    data TEXT NOT NULL
                );
                """
            )


def _match_to_dict(match: MatchResult) -> dict[str, Any]:
    data = asdict(match)
    data["job"] = asdict(match.job)
    return data


def _match_from_dict(data: dict[str, Any]) -> MatchResult:
    data["job"] = JobListing(**data["job"])
    return MatchResult(**data)


def _attempt_to_dict(attempt: ApplicationAttempt) -> dict[str, Any]:
    data = asdict(attempt)
    data["job"] = asdict(attempt.job)
    data["status"] = attempt.status.value
    return data


def _attempt_from_dict(data: dict[str, Any]) -> ApplicationAttempt:
    from .models import ApplicationStatus

    data["job"] = JobListing(**data["job"])
    data["status"] = ApplicationStatus(data["status"])
    data.setdefault("cover_letter", "")
    return ApplicationAttempt(**data)
