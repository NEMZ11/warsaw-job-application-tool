# Warsaw Job Application Tool

Local-first job matching and application tracker for Warsaw job searches.

## What it does

- Parses a PDF or DOCX CV locally.
- Scrapes Warsaw listings from configured sources:
  - Just Join IT: `https://justjoin.it/job-offers/warszawa`
  - No Fluff Jobs: `https://nofluffjobs.com/warszawa`
  - Pracuj.pl: `https://www.pracuj.pl/praca/warszawa;wp`
- Scores jobs by skill, title, keyword, and location overlap.
- Logs every match and application attempt in SQLite.
- Provides a simple local dashboard at `http://127.0.0.1:8000`.

## Safety model

The tool does **not** blindly submit applications. By default it prepares and logs high-scoring applications as `needs_manual_review`.

Automatic submission only runs when all of these are true:

1. `AUTO_APPLY_ENABLED=true`
2. The source adapter declares a permitted API submission flow.
3. The job has an apply endpoint that matches the adapter.
4. The CV profile contains the required applicant fields.

This protects against job-board rule violations, spammy behavior, and accidental personal-data sharing.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn job_app_tool.app:app --reload
```

Open `http://127.0.0.1:8000`.

## Environment

Optional:

```powershell
$env:AUTO_APPLY_ENABLED="true"
$env:MATCH_THRESHOLD="25"
$env:DATABASE_PATH="data/job_applications.sqlite3"
```

## Developer notes

Each major concern is isolated:

- `job_app_tool/cv_parser.py` extracts structured CV data.
- `job_app_tool/sources/` contains one scraper adapter per job board.
- `job_app_tool/matching.py` scores jobs against the parsed CV.
- `job_app_tool/application.py` controls application submission and consent checks.
- `job_app_tool/storage.py` stores parsed profiles, jobs, matches, and application attempts.
