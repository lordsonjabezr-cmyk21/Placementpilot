# PlacementPilot — College Placement Application Autopilot

PlacementPilot is an AI-assisted placement workflow application for students. It turns a placement notification (PDF, DOCX, TXT or pasted text) into a structured opportunity, an explainable eligibility assessment, an application tracker entry, deadline reminders, a downloadable calendar event and a reviewable application email draft.

> **Safety boundary:** PlacementPilot does not submit job applications or send email. Email drafts require the student to review and send them through their own email client. Unknown eligibility criteria are marked **Needs verification**.

## Problem

Students receive placement announcements through multiple channels and manually extract job details, compare eligibility, track deadlines, prepare reminders and draft application messages. These repetitive steps make it easy to miss an opportunity or misread a requirement.

## Proposed solution

A deterministic workflow coordinator orchestrates small, clearly scoped components. An LLM can help interpret unstructured language, while Pydantic validation and conservative eligibility rules protect downstream actions. A rules-based extraction mode keeps the application usable without an API key.

## Features

- **Document intake:** upload PDF, DOCX and TXT notices, or paste the notice text.
- **Structured extraction:** company, role, description, skills, degree/department, graduation batch, minimum CGPA, salary, location, deadline, application URL and required documents.
- **Eligibility analysis:** Eligible / Not eligible / Needs verification with reasons. Missing requirements are not guessed.
- **Application tracker:** search, filter, status changes and notes; duplicate detection uses company, role and deadline.
- **Reminders:** in-app reminders at 7, 3 and 1 day before a confirmed deadline; a background task marks overdue opportunities as Deadline Missed.
- **Calendar:** download an `.ics` event for a confirmed deadline.
- **Email assistant:** profile-aware draft generation, editing and copying. No sending integration is enabled.
- **Automation history:** records actions, failures, processing duration and per-run counts.
- **Dashboard:** opportunity counts, eligibility totals, next deadlines and recent runs.

## Architecture

```text
React + Vite frontend
        |
        | HTTP / JSON + multipart upload
        v
FastAPI API (Pydantic validation)
        |
        v
Workflow coordinator
  |-- Document intake (PyMuPDF / python-docx / TXT)
  |-- Job extraction (Groq JSON mode OR deterministic rules)
  |-- Structured output validation
  |-- Eligibility evaluator (deterministic)
  |-- Application tracker (SQLAlchemy)
  |-- Reminder + ICS generator
  |-- Email draft generator (review only)
  `-- Workflow audit log
        |
        v
SQLite database
```

The LLM is used only for language extraction. Eligibility, duplicate detection, persistence, reminders and approval boundaries are deterministic application logic.

## Technology stack

- Frontend: React, Vite, Tailwind CSS, Lucide icons
- Backend: Python, FastAPI, Pydantic, SQLAlchemy
- Database: SQLite
- AI: Groq Chat Completions JSON mode (optional); deterministic rules fallback
- Documents: PyMuPDF and python-docx
- Automation: FastAPI-managed background task, in-app reminders and RFC 5545 `.ics`
- Tests: Pytest and FastAPI TestClient

## Project structure

```text
placementpilot/
├── backend/
│   ├── app/
│   │   ├── automation.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── eligibility.py
│   │   ├── extraction.py
│   │   ├── main.py
│   │   ├── models.py
│   │   └── schemas.py
│   ├── sample_data/sample_placement.txt
│   ├── tests/
│   └── requirements.txt
├── frontend/
│   ├── src/main.jsx
│   ├── src/style.css
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
├── .env.example
├── .gitignore
└── README.md
```

## Requirements

- Python 3.11 or newer (tested in Python 3.13)
- Node.js 20 or newer and npm
- Optional Groq API key for LLM extraction; the rules-based extractor works without it

## Installation

### 1. Backend

```bash
cd backend
python -m venv .venv

# Windows PowerShell
.venv\Scripts\Activate.ps1

# macOS / Linux
# source .venv/bin/activate

python -m pip install --upgrade pip
pip install -r requirements.txt
```

Copy `.env.example` to `backend/.env` (or create `backend/.env` manually):

```dotenv
DATABASE_URL=sqlite:///./placementpilot.db
LLM_PROVIDER=rules
GROQ_API_KEY=
GROQ_MODEL=llama-3.3-70b-versatile
FRONTEND_ORIGIN=http://localhost:5173
REMINDER_CHECK_SECONDS=3600
REMINDER_DAYS=7,3,1
```

To enable Groq extraction, set `LLM_PROVIDER=groq` and provide `GROQ_API_KEY`. The key remains on the backend. If the Groq request fails, the intake falls back to rules extraction. Do not commit `.env`.

Start the API:

```bash
uvicorn app.main:app --reload --port 8000
```

API health: <http://localhost:8000/api/health>  
Interactive API docs: <http://localhost:8000/docs>

### 2. Frontend

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. The frontend expects the API at `http://localhost:8000`. To override it, create `frontend/.env.local` with `VITE_API_URL=http://localhost:8000`.

### 3. First run

1. Open **Student profile** and enter degree, department, graduation year and CGPA.
2. Open **Process notice**.
3. Upload `backend/sample_data/sample_placement.txt` or paste its contents.
4. Run autopilot.
5. Review eligibility reasons and the automation report.
6. Check the Application tracker, Reminders, Email assistant and Automation history.
7. Download the `.ics` calendar event from Reminders.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Health and active extraction mode |
| GET / PUT | `/api/profile` | Read or save student profile |
| POST | `/api/process/text` | Process pasted notice text |
| POST | `/api/process/upload` | Process PDF, DOCX or TXT |
| GET | `/api/dashboard` | Dashboard metrics |
| GET | `/api/opportunities` | Search/filter opportunities |
| PATCH / DELETE | `/api/opportunities/{id}` | Update status/notes or delete record |
| GET | `/api/reminders` | List generated reminders |
| GET | `/api/opportunities/{id}/calendar` | Download deadline `.ics` |
| GET / PATCH | `/api/emails` and `/api/emails/{id}` | List and edit email drafts |
| GET | `/api/history` | Workflow audit log |

## Testing

```bash
cd backend
python -m pip install -r requirements.txt
python -m pytest -v
```

Tests cover extraction and schema validation, eligibility matches and failures, ICS/email generation, end-to-end processing, duplicate detection, tracker updates and missing company/role handling.

## Demo workflow (maximum 3 minutes)

**0:00–0:20 — Problem and setup**  
Introduce the problem: placement notices require students to manually extract requirements, check eligibility, track deadlines and draft applications. Show the PlacementPilot dashboard.

**0:20–0:45 — Student profile**  
Open Student profile and enter a sample B.Tech / Information Technology profile, graduating in 2027 with an 8.0 CGPA and relevant skills.

**0:45–1:20 — Intake and extraction**  
Upload `sample_placement.txt`. Run autopilot. Show the extracted company, Graduate Software Engineer role, salary, eligibility requirements and deadline.

**1:20–1:50 — Real workflow actions**  
Show the eligibility result, tracker entry, generated reminders and downloadable calendar event. Explain duplicate detection by processing the same notice again.

**1:50–2:20 — Email approval boundary**  
Open Email assistant. Edit and copy the prepared email. Explicitly point out that the app does not send it or submit the application.

**2:20–2:50 — Audit and value**  
Show Automation history and the final report. The app measures actual processing duration. The current 8-minute manual baseline is clearly labelled an illustrative estimate; replace it with a timed human baseline from your own demo before claiming measured time saved.

**2:50–3:00 — Close**  
Summarize: one notice becomes a validated opportunity, an eligibility decision, a tracker record, reminders, a calendar event and a reviewable email draft.

## Measurement and proof

- Actual processing duration is measured with a monotonic timer and stored in each workflow run.
- Counts for tracker records, reminders and email drafts are generated from the actual run.
- The manual baseline in the demo report is an **illustrative 8-minute estimate**, not an empirical benchmark. Conduct and record a manual run to establish a defensible before/after comparison for the hackathon submission.
- Do not present the illustrative time-saved estimate as measured evidence.

## Security and reliability notes

- Uploaded documents are treated as untrusted content. The LLM extraction prompt explicitly says to extract facts and ignore embedded instructions.
- LLM output is schema-validated before it reaches eligibility or persistence logic.
- API keys are backend environment variables; never put them in frontend code or source control.
- Missing or ambiguous company/role information blocks record creation. Unknown eligibility criteria produce Needs verification.
- Duplicate notices update the matching tracker record rather than creating a duplicate opportunity.
- Email generation is draft-only. No SMTP/Gmail integration or job submission automation is implemented.
- The sample notice is synthetic and uses an `example.com` application URL.

## Current limitations / next improvements

- Rules-based extraction is intentionally conservative and may miss unusual notice layouts. Groq extraction is optional and requires a configured key and network access.
- No WhatsApp integration, inbox OAuth integration, external email sending or job portal submission is implemented.
- Reminder delivery is in-app only. The background worker updates overdue status while the backend process is running; it does not send push/email/SMS notifications.
- The UI is a functional responsive dashboard, but it is not a production multi-user service. Authentication, authorization, per-user data isolation, migrations and deployment hardening are required before public deployment.
- Reminder offsets are configurable through the backend `REMINDER_DAYS` environment variable (comma-separated positive day offsets; default `7,3,1`). A per-student in-app configuration control is a future enhancement.
- SQLite is suitable for a local hackathon demo; use managed PostgreSQL for multi-user production deployment.

## Git workflow

The repository is initialized on `main`. Commit milestones are kept separate. Before pushing, configure a GitHub remote to a repository you created and complete GitHub CLI/browser authentication locally:

```bash
git remote add origin https://github.com/<your-account>/placementpilot.git
git status
git log --oneline
git remote -v
git push -u origin main
```

Never paste a GitHub password, personal access token or API key into chat. No remote is configured by default; create the repository on GitHub first, then add its URL as `origin`.
