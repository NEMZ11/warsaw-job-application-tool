from __future__ import annotations

import os
import shutil
from pathlib import Path

import httpx
from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse

from .application import ApplicationService
from .config import load_settings
from .cv_parser import CVParseError, parse_cv
from .matching import rank_jobs
from .models import ApplicationStatus
from .sources import DEFAULT_SOURCES
from .sources.base import SourceError
from .storage import Storage

settings = load_settings()
os.makedirs(settings.upload_dir, exist_ok=True)
storage = Storage(settings.database_path)
application_service = ApplicationService(settings)
app = FastAPI(title="Warsaw Job Application Tool", version="1.0.0")


@app.get("/", response_class=HTMLResponse)
async def dashboard() -> str:
    """Serve the local dashboard without requiring a separate frontend build step."""

    return DASHBOARD_HTML


@app.post("/api/cv")
async def upload_cv(file: UploadFile = File(...)) -> dict:
    """Upload, validate, parse, and store a CV locally."""

    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(status_code=400, detail="Only PDF and DOCX files are supported.")

    destination = settings.upload_dir / f"cv{suffix}"
    try:
        with destination.open("wb") as output:
            shutil.copyfileobj(file.file, output)
        profile = parse_cv(destination)
    except CVParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        file.file.close()

    storage.save_profile(profile)
    return {
        "name": profile.name,
        "email": profile.email,
        "phone": profile.phone,
        "skills": profile.skills,
        "job_titles": profile.job_titles,
        "education": profile.education,
        "experience": profile.experience,
    }


@app.post("/api/jobs/fetch")
async def fetch_jobs(limit_per_source: int = 25) -> dict:
    """Fetch fresh Warsaw jobs from every configured source adapter."""

    if not 1 <= limit_per_source <= 100:
        raise HTTPException(status_code=400, detail="limit_per_source must be between 1 and 100.")

    jobs = []
    errors = []
    headers = {"User-Agent": settings.user_agent}
    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds, headers=headers, follow_redirects=True) as client:
        for source in DEFAULT_SOURCES:
            try:
                jobs.extend(await source.fetch(client, limit=limit_per_source))
            except SourceError as exc:
                errors.append({"source": source.name, "error": str(exc)})

    storage.save_jobs(jobs)
    return {"count": len(jobs), "errors": errors, "jobs": [job.__dict__ for job in jobs]}


@app.post("/api/matches")
async def match_jobs() -> dict:
    """Rank stored jobs against the current parsed CV profile."""

    profile = storage.load_profile()
    if profile is None:
        raise HTTPException(status_code=400, detail="Upload a CV before matching jobs.")

    jobs = storage.load_jobs()
    if not jobs:
        raise HTTPException(status_code=400, detail="Fetch jobs before matching.")

    matches = rank_jobs(profile, jobs)
    storage.save_matches(matches)
    return {"threshold": settings.match_threshold, "matches": [_match_payload(match) for match in matches]}


@app.post("/api/applications/apply-high-scoring")
async def apply_high_scoring() -> dict:
    """Prepare or submit applications for matches that meet the configured threshold."""

    profile = storage.load_profile()
    if profile is None:
        raise HTTPException(status_code=400, detail="Upload a CV before applying.")

    matches = [match for match in storage.load_matches() if match.score >= settings.match_threshold]
    attempts = []
    for match in matches:
        attempt = await application_service.apply(profile, match)
        storage.save_application_attempt(attempt)
        attempts.append(attempt)

    return {
        "auto_apply_enabled": settings.auto_apply_enabled,
        "threshold": settings.match_threshold,
        "attempts": [
            {
                "title": attempt.job.title,
                "company": attempt.job.company,
                "score": attempt.score,
                "status": attempt.status.value,
                "message": attempt.message,
                "attempted_at": attempt.attempted_at,
            }
            for attempt in attempts
        ],
    }


@app.post("/api/applications/prepare-one")
async def prepare_one(payload: dict = Body(...)) -> dict:
    """Prepare one assisted application package from an existing match."""

    profile = storage.load_profile()
    if profile is None:
        raise HTTPException(status_code=400, detail="Upload a CV before applying.")

    source = str(payload.get("source", "")).strip()
    source_id = str(payload.get("source_id", "")).strip()
    if not source or not source_id:
        raise HTTPException(status_code=400, detail="source and source_id are required.")

    match = next(
        (item for item in storage.load_matches() if item.job.source == source and item.job.source_id == source_id),
        None,
    )
    if match is None:
        raise HTTPException(status_code=404, detail="Match was not found. Re-run ranking first.")

    attempt = await application_service.apply(profile, match)
    storage.save_application_attempt(attempt)
    return {
        "title": attempt.job.title,
        "company": attempt.job.company,
        "source": attempt.job.source,
        "source_id": attempt.job.source_id,
        "score": attempt.score,
        "status": attempt.status.value,
        "message": attempt.message,
        "cover_letter": attempt.cover_letter,
        "attempted_at": attempt.attempted_at,
        "url": attempt.job.url,
    }


@app.post("/api/applications/mark-submitted")
async def mark_submitted(payload: dict = Body(...)) -> dict:
    """Mark an assisted application as submitted after the user completes the job-board form."""

    source = str(payload.get("source", "")).strip()
    source_id = str(payload.get("source_id", "")).strip()
    score = int(payload.get("score", 0))
    if not source or not source_id:
        raise HTTPException(status_code=400, detail="source and source_id are required.")

    job = storage.find_job(source, source_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job was not found in local storage.")

    from .models import ApplicationAttempt

    attempt = ApplicationAttempt(
        job=job,
        score=score,
        status=ApplicationStatus.SUBMITTED,
        message="Marked submitted by user after completing the application page.",
    )
    storage.save_application_attempt(attempt)
    return {"status": attempt.status.value, "attempted_at": attempt.attempted_at}


@app.get("/api/state")
async def state() -> dict:
    """Return dashboard state from local storage."""

    profile = storage.load_profile()
    jobs = storage.load_jobs()
    matches = storage.load_matches()
    attempts = storage.load_application_attempts()
    return {
        "profile": None if profile is None else {
            "name": profile.name,
            "email": profile.email,
            "phone": profile.phone,
            "skills": profile.skills,
            "job_titles": profile.job_titles,
        },
        "jobs_count": len(jobs),
        "matches": [_match_payload(match) for match in matches[:50]],
        "applications": [
            {
                "title": attempt.job.title,
                "company": attempt.job.company,
                "source": attempt.job.source,
                "source_id": attempt.job.source_id,
                "score": attempt.score,
                "status": attempt.status.value,
                "message": attempt.message,
                "cover_letter": attempt.cover_letter,
                "attempted_at": attempt.attempted_at,
                "url": attempt.job.url,
            }
            for attempt in attempts[:50]
        ],
        "settings": {
            "threshold": settings.match_threshold,
            "auto_apply_enabled": settings.auto_apply_enabled,
            "cv_path": str(settings.upload_dir / "cv.pdf") if (settings.upload_dir / "cv.pdf").exists() else str(settings.upload_dir / "cv.docx"),
        },
    }


def _match_payload(match) -> dict:
    return {
        "title": match.job.title,
        "source_id": match.job.source_id,
        "company": match.job.company,
        "source": match.job.source,
        "location": match.job.location,
        "url": match.job.url,
        "score": match.score,
        "matched_skills": match.matched_skills,
        "matched_titles": match.matched_titles,
        "matched_keywords": match.matched_keywords,
        "reason": match.reason,
        "above_threshold": match.score >= settings.match_threshold,
    }


DASHBOARD_HTML = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Warsaw Job Application Tool</title>
  <style>
    :root {
      color-scheme: light;
      --bg: #f7f8fb;
      --panel: #ffffff;
      --text: #17202a;
      --muted: #667085;
      --line: #dde3ee;
      --accent: #0f766e;
      --accent-dark: #115e59;
      --warn: #b45309;
      --ok: #047857;
      --bad: #b91c1c;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      line-height: 1.45;
    }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 24px;
      padding: 28px 36px 18px;
      border-bottom: 1px solid var(--line);
      background: #fff;
    }
    h1 { margin: 0; font-size: 28px; letter-spacing: 0; }
    main { padding: 28px 36px 44px; display: grid; gap: 24px; }
    .grid { display: grid; grid-template-columns: 360px 1fr; gap: 24px; align-items: start; }
    .panel {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 18px;
      box-shadow: 0 8px 24px rgba(16, 24, 40, 0.04);
    }
    .stack { display: grid; gap: 14px; }
    .row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .actions { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
    button, input::file-selector-button {
      border: 0;
      border-radius: 6px;
      padding: 10px 12px;
      background: var(--accent);
      color: white;
      font-weight: 700;
      font-size: 14px;
      cursor: pointer;
    }
    button:hover, input::file-selector-button:hover { background: var(--accent-dark); }
    input[type="file"] {
      width: 100%;
      border: 1px dashed var(--line);
      border-radius: 8px;
      padding: 14px;
      background: #fbfcff;
      color: var(--muted);
    }
    h2 { margin: 0 0 12px; font-size: 18px; }
    p { margin: 0; color: var(--muted); }
    .metric { display: grid; gap: 4px; }
    .metric strong { font-size: 24px; }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; }
    .chip {
      border: 1px solid var(--line);
      border-radius: 999px;
      padding: 4px 8px;
      font-size: 12px;
      color: var(--muted);
      background: #fff;
    }
    table { width: 100%; border-collapse: collapse; font-size: 14px; }
    th, td { padding: 12px 10px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
    th { color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .04em; }
    a { color: var(--accent-dark); font-weight: 700; text-decoration: none; }
    .score { font-weight: 800; color: var(--accent-dark); }
    .status { font-weight: 800; }
    .status.needs_manual_review { color: var(--warn); }
    .status.prepared { color: var(--warn); }
    .status.submitted { color: var(--ok); }
    .status.blocked_by_policy, .status.failed { color: var(--bad); }
    .notice { padding: 12px; border-radius: 8px; background: #ecfdf5; color: #065f46; border: 1px solid #a7f3d0; }
    .error { background: #fef2f2; color: #991b1b; border-color: #fecaca; }
    @media (max-width: 900px) {
      header, main { padding-left: 18px; padding-right: 18px; }
      header, .grid { grid-template-columns: 1fr; display: grid; }
      .actions { grid-template-columns: 1fr; }
      table { display: block; overflow-x: auto; white-space: nowrap; }
    }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>Warsaw Job Application Tool</h1>
      <p>Local CV parsing, job matching, guarded application tracking.</p>
    </div>
    <div class="row">
      <div class="metric"><span>Match threshold</span><strong id="threshold">60</strong></div>
      <div class="metric"><span>Auto apply</span><strong id="autoApply">Off</strong></div>
    </div>
  </header>
  <main>
    <div id="message" class="notice" hidden></div>
    <section class="grid">
      <div class="stack">
        <div class="panel">
          <h2>CV</h2>
          <div class="stack">
            <input id="cvFile" type="file" accept=".pdf,.docx" />
            <button onclick="uploadCv()">Upload and parse</button>
            <div id="profile"><p>No CV parsed yet.</p></div>
          </div>
        </div>
        <div class="panel">
          <h2>Workflow</h2>
          <div class="actions">
            <button onclick="fetchJobs()">Fetch jobs</button>
            <button onclick="matchJobs()">Rank matches</button>
            <button onclick="applyJobs()">Run auto apply</button>
          </div>
        </div>
        <div class="panel">
          <h2>Sources</h2>
          <p>Just Join IT, No Fluff Jobs, and Pracuj.pl Warsaw listing pages.</p>
        </div>
      </div>
      <div class="stack">
        <div class="panel">
          <h2>Top Matches</h2>
          <table>
            <thead><tr><th>Score</th><th>Role</th><th>Source</th><th>Evidence</th><th>Action</th></tr></thead>
            <tbody id="matches"><tr><td colspan="5">No matches yet.</td></tr></tbody>
          </table>
        </div>
        <div class="panel">
          <h2>Application Log</h2>
          <table>
            <thead><tr><th>Status</th><th>Role</th><th>Score</th><th>Message</th><th>Apply</th><th>Date</th></tr></thead>
            <tbody id="applications"><tr><td colspan="6">No application attempts yet.</td></tr></tbody>
          </table>
        </div>
      </div>
    </section>
  </main>
  <script>
    async function api(path, options = {}) {
      const response = await fetch(path, options);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Request failed');
      return data;
    }
    function showMessage(text, isError = false) {
      const el = document.getElementById('message');
      el.textContent = text;
      el.hidden = false;
      el.className = isError ? 'notice error' : 'notice';
    }
    async function uploadCv() {
      try {
        const file = document.getElementById('cvFile').files[0];
        if (!file) throw new Error('Choose a PDF or DOCX CV first.');
        const form = new FormData();
        form.append('file', file);
        await api('/api/cv', { method: 'POST', body: form });
        showMessage('CV parsed locally.');
        await refresh();
      } catch (error) { showMessage(error.message, true); }
    }
    async function fetchJobs() {
      try {
        const data = await api('/api/jobs/fetch', { method: 'POST' });
        showMessage(`Fetched ${data.count} jobs. ${data.errors.length ? 'Some sources had errors.' : ''}`);
        await refresh();
      } catch (error) { showMessage(error.message, true); }
    }
    async function matchJobs() {
      try {
        const data = await api('/api/matches', { method: 'POST' });
        showMessage(`Ranked ${data.matches.length} jobs.`);
        await refresh();
      } catch (error) { showMessage(error.message, true); }
    }
    async function applyJobs() {
      try {
        const data = await api('/api/applications/apply-high-scoring', { method: 'POST' });
        showMessage(`Processed ${data.attempts.length} high-scoring application records.`);
        await refresh();
      } catch (error) { showMessage(error.message, true); }
    }
    async function refresh() {
      const data = await api('/api/state');
      document.getElementById('threshold').textContent = data.settings.threshold;
      document.getElementById('autoApply').textContent = data.settings.auto_apply_enabled ? 'On' : 'Off';
      renderProfile(data.profile, data.jobs_count);
      renderMatches(data.matches);
      renderApplications(data.applications);
    }
    function renderProfile(profile, jobsCount) {
      const el = document.getElementById('profile');
      if (!profile) {
        el.innerHTML = `<p>No CV parsed yet.</p><p>${jobsCount} jobs in local storage.</p>`;
        return;
      }
      el.innerHTML = `
        <p><strong>${profile.name || 'Name not found'}</strong></p>
        <p>${profile.email || 'Email not found'} · ${profile.phone || 'Phone not found'}</p>
        <p>${jobsCount} jobs in local storage.</p>
        <div class="chips">${profile.skills.map(skill => `<span class="chip">${skill}</span>`).join('')}</div>
      `;
    }
    function renderMatches(matches) {
      const el = document.getElementById('matches');
      if (!matches.length) {
        el.innerHTML = '<tr><td colspan="5">No matches yet.</td></tr>';
        return;
      }
      el.innerHTML = matches.map(match => `
        <tr>
          <td class="score">${match.score}</td>
          <td><a href="${match.url}" target="_blank" rel="noreferrer">${match.title}</a><br><span>${match.company} · ${match.location}</span></td>
          <td>${match.source}</td>
          <td>${match.reason}<div class="chips">${match.matched_skills.map(skill => `<span class="chip">${skill}</span>`).join('')}</div></td>
          <td>${match.above_threshold ? `<button onclick='prepareOne(${JSON.stringify(match)})'>Apply</button>` : ''}</td>
        </tr>
      `).join('');
    }
    async function prepareOne(match) {
      await api('/api/applications/prepare-one', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source: match.source, source_id: match.source_id })
      });
      window.open(match.url, '_blank', 'noopener');
      showMessage('Application package prepared. Opened the apply page; attach your CV and mark submitted when done.');
      await refresh();
    }
    async function markSubmitted(app) {
      await api('/api/applications/mark-submitted', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source: app.source, source_id: app.source_id, score: app.score })
      });
      showMessage('Application marked submitted.');
      await refresh();
    }
    async function copyText(text) {
      await navigator.clipboard.writeText(text || '');
      showMessage('Cover note copied.');
    }
    function renderApplications(applications) {
      const el = document.getElementById('applications');
      if (!applications.length) {
        el.innerHTML = '<tr><td colspan="6">No application attempts yet.</td></tr>';
        return;
      }
      el.innerHTML = applications.map(app => `
        <tr>
          <td class="status ${app.status}">${app.status}</td>
          <td><a href="${app.url}" target="_blank" rel="noreferrer">${app.title}</a><br><span>${app.company} · ${app.source}</span></td>
          <td class="score">${app.score}</td>
          <td>${app.message}</td>
          <td><div class="row"><button onclick="window.open('${app.url}', '_blank', 'noopener')">Open</button><button onclick='copyText(${JSON.stringify(app.cover_letter || '')})'>Copy note</button><button onclick='markSubmitted(${JSON.stringify(app)})'>Done</button></div></td>
          <td>${new Date(app.attempted_at).toLocaleString()}</td>
        </tr>
      `).join('');
    }
    refresh().catch(error => showMessage(error.message, true));
  </script>
</body>
</html>
"""
