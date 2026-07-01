from __future__ import annotations

from abc import ABC, abstractmethod

import httpx

from ..models import JobListing


class SourceError(RuntimeError):
    """Raised when a job source cannot be fetched or parsed."""


class JobSource(ABC):
    """Base contract for every job source integration."""

    name: str
    start_url: str
    permits_auto_apply: bool = False

    @abstractmethod
    async def fetch(self, client: httpx.AsyncClient, limit: int) -> list[JobListing]:
        """Return normalized Warsaw job listings."""


def clean_text(value: str | None) -> str:
    return " ".join((value or "").split())


def absolute_url(base_url: str, maybe_relative: str | None) -> str:
    if not maybe_relative:
        return base_url
    return str(httpx.URL(base_url).join(maybe_relative))
