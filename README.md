# PlacementPilot — Autonomous College Placement Application Autopilot

PlacementPilot is an autonomous placement workflow system (Vlinder AI Agent Hackathon — Track 1: Autopilot). It observes incoming placement notices (via interactive upload/paste or an autonomous background inbox watcher), extracts and validates job criteria, recalls persistent student memory, deterministically evaluates eligibility, plans and executes permitted tools through a typed `ToolRegistry`, routes artifacts conditionally, and enforces a strict version-bound human approval gate before any external email leaves the system.

> **Security & Approval Boundary:** Local database updates, derived `placement_tracker.csv` exports, RFC 5545 `.ics` calendar files, inbox archival, and student notifications execute autonomously. Outbound recruiter emails (`send_external_email`) require explicit version- and hash-bound student approval (`AWAITING_APPROVAL -> APPROVED -> SENT / EXPORTED`).

## Architecture Highlights

- **Pipeline:** `Intake -> Normalization & SHA-256 -> Extraction & Safety Scan -> Memory Recall -> Deterministic Eligibility -> Plan-and-Execute -> Typed ToolRegistry -> Verification -> Memory Update -> Execution Report` ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)).
- **Background Worker (`worker.py`):** Integrated into FastAPI `lifespan` with atomic `.processing` claiming, startup crash recovery, SHA-256 duplicate prevention, malformed file quarantine, optional TLS IMAP polling, overdue deadline transitions, and due reminder sweeps with exponential backoff.
- **11-View Dashboard (`frontend/src/main.jsx`):** Dashboard, Placement Inbox, Upload & Extraction, Eligibility Analysis, Application Tracker, Agent Activity & Trace, Reminders & Calendar, Email Approval Center, Student Profile & Memory, Automation History, and Settings & Integrations.
- **10-Notice Repeatable Benchmark (`benchmark.py`):** Tests 10 scenarios (2 Eligible, 2 Needs Verification, 2 Not Eligible, 1 Duplicate, 1 Malformed PDF, 1 Prompt Injection, 1 SSRF URL) and writes `data/reports/benchmark_report.json`.

## Setup & Run

### 1. Backend
```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend
```bash
cd frontend
npm install
npm run dev
```
Open <http://localhost:5173>.

### 3. Tests
```bash
cd backend
python -m pytest -v
```

## Documentation

- [docs/ENGINEERING_AUDIT.md](docs/ENGINEERING_AUDIT.md)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/SECURITY.md](docs/SECURITY.md)
- [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md)
- [DEMO_SCRIPT.md](DEMO_SCRIPT.md)
