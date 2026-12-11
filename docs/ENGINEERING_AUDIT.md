# PlacementPilot Engineering Audit

**Audit Date:** 2026-12-11  
**Scope:** Full repository inspection (`backend/`, `frontend/`, `tests/`, `.env.example`, `README.md`, Git history) against the Vlinder AI Agent Hackathon Track 1 (Autopilot) Master Engineering specification.

---

## 1. Repository & Git State

- Branch: `main`
- Existing committed milestones:
  - `7f3d25c` — `chore: scaffold PlacementPilot project and demo assets`
  - `3a10530` — `feat: implement placement intake and automation API`
  - `3b14e0a` — `feat: build responsive PlacementPilot dashboard`
  - `619f626` — `docs: add hackathon demo script and polish timestamps`
- Current working tree contains an initial autopilot expansion (`agent.py`, `tools.py`, `worker.py`, `memory.py`) with 15 passing tests in `backend/tests/test_workflow.py`, alongside several architectural, security, persistence, and product gaps documented below.

---

## 2. Existing Functionality (Verified in Source)

| Area | Current State | Verification Notes |
|---|---|---|
| Document intake (`extraction.py`) | Supports `.txt`, `.pdf` (PyMuPDF), `.docx` (python-docx + stdlib zip XML fallback), `.eml` (stdlib `email.parser`). | Verified in `test_pdf_docx_and_eml_extraction`. |
| Rules & LLM extraction (`extraction.py`) | Regex-based conservative rules extractor + optional OpenAI-compatible/Groq JSON extraction with fallback. | Rules extraction verified; LLM path mocked only for planner test. |
| Eligibility evaluation (`eligibility.py`) | Deterministic checks for degree, department, graduation batch, CGPA, plus preference/skill-gap scoring. | Verified for Eligible, Not eligible, and Needs verification. |
| Application tracker (`models.py`, `main.py`, `automation.py`) | SQLite `Opportunity` model with `(company, role, deadline)` uniqueness + CSV export (`placement_tracker.csv`). | Verified in `test_api_complete_workflow_and_duplicate`. |
| Calendar & reminders (`automation.py`, `worker.py`) | RFC 5545 `.ics` file generation per opportunity and combined feed; persistent `Reminder` rows and background sweeper. | Verified in `test_ics_and_email` and `test_due_reminder_and_overdue_deadline_sweeper`. |
| Background inbox (`worker.py`) | Polls `data/inbox/` for supported files, runs workflow, moves files to `data/archive/{bucket}/`. | Verified in `test_background_inbox_scan_and_demo_batch`. |

---

## 3. Missing Functionality

1. **Relational Persistence Gaps (`models.py`):** Missing dedicated SQLAlchemy models for `SourceDocument` (SHA-256 hash, MIME/type, processing state, retry count), `WorkflowStep`, `ToolExecution`, `Approval` (bound to draft version/hash), `MemoryRecord` (inspectable/editable/deletable persistent memory), `Notification`, and `ApplicationHistory`.
2. **Backlog Restrictions & Contradiction Detection (`extraction.py`, `eligibility.py`):** `StudentProfile` does not track `active_backlogs`, and extraction does not parse backlog limits or flag contradictory criteria in notices.
3. **Real Typed Tool Execution (`tools.py`):** `ToolRegistry` currently registers metadata specs with dummy `lambda **kw: kw` handlers rather than enforcing Pydantic input/output validation, timeouts, retry policies, and `ToolExecution` DB logging at invocation time.
4. **Full Email Approval State Machine (`models.py`, `automation.py`, `main.py`):** Missing `DRAFT -> AWAITING_APPROVAL -> APPROVED -> SENDING -> SENT / EXPORTED / FAILED` transitions, version/hash-bound `Approval` records, approval invalidation on edit, and separation between `.eml` export and verified SMTP `Sent`.
5. **Atomic Claiming & Restart Recovery (`worker.py`):** `scan_inbox_once` reads files directly without atomic `.processing` claiming or startup recovery of stale claims, and lacks SHA-256 document-hash deduplication before re-processing.
6. **Security Hardening (`main.py`, `extraction.py`):** Missing magic-byte/MIME validation, configurable API authentication on sensitive endpoints, sliding-window rate limiting, and explicit `MemoryRecord` user controls.
7. **Frontend Coverage (`frontend/src/main.jsx`):** Currently has 7 tabs instead of the full 11 operational views (missing dedicated Placement Inbox, Eligibility Analysis detail view, Agent Activity & Trace inspector, Memory Manager, and Settings & Benchmark view).
8. **10-Notice Benchmark & Machine-Readable Report:** Only 3 sample notices exist; missing the 10-scenario deterministic benchmark suite and generated JSON benchmark report.

---

## 4. Broken or Flawed Behavior Identified

1. **Premature `Applied` Status Transition (`main.py`):** `approve_and_send_email` currently sets `opp.application_status = "Applied"` even when SMTP is not configured and the email was only exported to a local `.eml` file. Exporting a file must **not** mark an opportunity as `Applied`.
2. **Side-Effect DB Creation on Module Import (`main.py`):** `Base.metadata.create_all(bind=engine)` runs at import time in `main.py`, creating `backend/placementpilot.db` even during unit test collection before fixtures override `get_db`.
3. **Hardcoded Manual Baseline (`main.py`, `frontend/src/main.jsx`):** The 8-minute manual reference cannot be customized/recorded by the user cleanly, and per-step manual breakdown isn't stored or reported separately from measured runtime.
4. **Unverified Frontend Production Build:** `frontend/node_modules` is not installed in the workspace yet, so `vite build` has not been verified.

---

## 5. Security Concerns

1. **Tool Enforcement Boundary:** Tool permissions must be enforced inside `ToolRegistry.execute()` itself, not only inside `_llm_plan_if_enabled()`, so no code path can invoke an `EXTERNAL_REQUIRES_APPROVAL` tool autonomously.
2. **Draft Tampering / Approval Replay:** Without `content_hash` and `version` binding, editing a draft after approval could allow sending unapproved content.
3. **Unauthenticated Sensitive Mutations:** Deleting records, modifying profile/memory, triggering inbox scans, and approving external dispatches should support `API_AUTH_TOKEN` authentication when configured.
4. **Untrusted File Validation:** Relying solely on filename suffixes (`.pdf`, `.docx`) without inspecting magic bytes/structure can let malformed or disguised files reach parsers.

---

## 6. Test Coverage Gaps

- No unit tests for: backlog eligibility, contradictory notice detection, magic-byte MIME validation, tool registry schema/timeout/retry/risk enforcement, `MemoryRecord` CRUD/provenance, and approval invalidation on draft edit.
- No integration tests for: atomic worker claiming / stale claim recovery, SHA-256 duplicate document skipping, rate limiting, and API key auth enforcement (`401`/`403`).
- No 10-notice deterministic end-to-end benchmark generating a machine-readable JSON report.

---

## 7. Recommended Implementation Sequence

1. **Phase 2:** Upgrade SQLAlchemy models, migrations, and Pydantic contracts (`SourceDocument`, `WorkflowExecution`, `WorkflowStep`, `ToolExecution`, `Approval`, `MemoryRecord`, `Notification`, `ApplicationHistory`, `active_backlogs`).
2. **Phase 3:** Harden `extraction.py`, `eligibility.py`, and security controls (magic-byte validation, backlog parsing, contradiction flags, auth/rate-limiting).
3. **Phase 4:** Implement real `ToolRegistry.execute(...)` with Pydantic validation, timeouts, retries, and `WorkflowCoordinator` (`agent.py`).
4. **Phase 5:** Upgrade `worker.py` with atomic file claiming, crash recovery, SHA-256 deduplication, and retry/quarantine handling.
5. **Phase 6:** Implement the strict `EmailDraft` + `Approval` state machine (`DRAFT -> AWAITING_APPROVAL -> APPROVED -> SENDING -> SENT / EXPORTED / FAILED`) and fix `Applied` status rule.
6. **Phase 7:** Expand `frontend/src/main.jsx` and `style.css` to cover all 11 views cleanly.
7. **Phase 8:** Build the 10-notice deterministic benchmark runner, expand `tests/`, run `pytest`, build `frontend`, and update `docs/` (`ARCHITECTURE.md`, `SECURITY.md`, `TEST_RESULTS.md`, `README.md`, `DEMO_SCRIPT.md`).

---

## 8. Final Pre-Release Defect Audit & Resolution (2026-12-11)

| Severity | Component | Defect Identified | Resolution Applied |
|---|---|---|---|
| **P0** | `agent.py` (`h_upsert`) | `Opportunity(**data, ..., source_references=...)` passed `source_references` twice, causing `TypeError` inside `upsert_opportunity_tracker`; also lacked `IntegrityError` recovery for concurrent identical inserts and `if opp:` guard before `db.refresh(opp)`. | Removed duplicate keyword argument, added `IntegrityError` rollback/re-query handler, and guarded `if opp: db.refresh(opp)`. |
| **P0** | `tools.py` (`ToolRegistry.execute`) | On handler failure mid-transaction, logging `ToolExecution(..., status="failed")` without `db.rollback()` risked `PendingRollbackError`. | Added `db.rollback()` on exception before writing the failure audit row. |
| **P0** | `main.py` (`PATCH /api/emails/{draft_id}`) | Accepted unvalidated `recipient_email` strings on draft edit. | Enforced `validate_email_address()` returning HTTP `422` on invalid addresses. |
| **P1** | `main.py` (`POST /api/process/upload`) | Read entire upload into memory before checking size limit. | Bounded read to `MAX_FILE_BYTES + 1` returning HTTP `413`. |
| **P1** | `automation.py` (`sync_tracker_csv`) | Non-atomic CSV overwrite could collide under concurrent requests. | Switched to temp-file write + `os.replace()`. |
| **P1** | `extraction.py` (`_read_eml`) | HTML-only `.eml` notices lost body content. | Added safe HTML-to-plain-text fallback (`html.unescape` + tag stripping). |
| **P1** | `worker.py` (`worker_state` & retries) | Missing `last_files_detected` / `autonomous_failed_count` / `autonomous_duplicates_count` counters; missing `db.rollback()` on reminder retry failure. | Added counters and rollback before updating `retry_count`. |
| **P2** | `frontend/src/main.jsx` & `style.css` | Dashboard lacked dedicated Background Worker status card; Agent Trace omitted explicit plan steps/failures/approval badge; Email Center needed distinct styling for all 7 states + Re-approve on `FAILED`. | Added Background Worker card, full 6-part Agent Trace layout, approval log display, and 7-state pill styles. |
