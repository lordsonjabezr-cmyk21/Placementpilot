# PlacementPilot Test & Benchmark Results

**Last Verified Run:** 2026-12-11

## 1. Backend Compilation & Test Suite

- **Compilation:** `python -m compileall -q backend/app` (exit code 0)
- **Test Command:** `cd backend && python -m pytest -v`
- **Result:** **20 passed, 0 failed** (5.59s)

| Category | Test | Verified Behavior |
|---|---|---|
| Extraction & Validation | `test_rules_extraction_and_contradictions` | Extracts company, role, batch, CGPA, backlog limit, deadline, recruiter email, source references; flags contradictory CGPA/batch lines. |
| Extraction & Validation | `test_validation_rejects_invalid_cgpa` | Rejects out-of-range CGPA (`> 10`) via Pydantic validation. |
| Extraction & Formats | `test_pdf_docx_and_eml_extraction` | Parses real PDF, DOCX, and EML payloads. |
| Security | `test_security_scanners_and_magic_validation` | Flags prompt-injection strings, blocks `127.0.0.1` & `javascript:` URLs, rejects corrupt PDF/DOCX/binary TXT magic bytes. |
| Security | `test_api_auth_and_rate_limiting` | Verifies unauthenticated `401` on all protected routes, registration, duplicate rejection (`409`), wrong-password `401`, login session access, immediate server-side revocation on `/api/auth/logout` (`401`), `API_AUTH_TOKEN` (`403`/`200`), and `429` rate limiting. |
| Hardening | `test_hardening_oversized_upload_invalid_recipient_html_eml_and_contradictions` | Verifies HTTP `413` on >10 MB uploads, HTML-only `.eml` parsing, contradiction routing to `Needs verification`, HTTP `422` on invalid recipient email, and `/api/health` active worker state. |
| Eligibility | `test_eligibility_checks_and_backlogs` | Evaluates Eligible, Not eligible (active backlogs > limit), and Needs verification (missing CGPA). |
| Tool Registry | `test_tool_registry_enforces_risk_tiers_and_retries` | Retries transient local tool failures, blocks `send_external_email` without authorization, rejects unknown tools. |
| Agent Safety | `test_llm_planner_blocks_external_send_tool` | Mocked Groq LLM planner strips unauthorized `send_external_email` and unknown tools while preserving file routing. |
| Approval Flow | `test_email_approval_state_machine_and_invalidation` | Blocks unapproved send, approves v1, invalidates approval on edit (v2), exports `.eml` without setting `Applied`, blocks duplicate dispatch. |
| Memory & Baseline | `test_memory_crud_and_baseline_calibration` | Full CRUD on `MemoryRecord` and custom manual baseline calculation. |
| Worker & IMAP | `test_stale_claim_recovery_and_mocked_imap` | Recovers `.processing` claims; polls mocked TLS `IMAP4_SSL` into inbox `.eml` files. |
| Worker & Reminders | `test_due_reminder_and_overdue_deadline_sweeper` | Marks past-deadline opportunities `Deadline Missed` and dispatches due reminder notifications. |
| End-to-End API | `test_api_complete_workflow_and_duplicate`, `test_status_update`, `test_missing_company_or_role_is_rejected`, `test_upload_endpoint_accepts_txt`, `test_background_inbox_scan_and_demo_batch` | Covers intake, deduplication, CSV export, `.ics` feed, status history, and 3-notice autonomous inbox batch. |
| 10-Notice Benchmark | `test_ten_notice_benchmark_end_to_end` | Verifies all 10 scenarios end-to-end and `benchmark_report.json` generation. |

## 2. Frontend Production Build

- **Command:** `cd frontend && npm run build`
- **Result:** **Succeeded in 1.50s** (`vite v8.4.2`, 2210 modules transformed)
- **Artifacts:** `dist/index.html` (0.42 kB), `dist/assets/index-B7kcgz82.css` (22.10 kB), `dist/assets/index-Cci9x7DY.js` (279.30 kB)

## 3. Standalone 10-Notice Benchmark & Live Server Probe

- **10-Notice Benchmark (Isolated SQLite + Rules Mode):**
  - `total_staged`: 10 | `processed_success`: 8 | `duplicates_skipped`: 1 | `malformed_quarantined`: 1
  - `measured_total_seconds`: 0.817s (`0.0817s` per notice average)
  - `manual_total_reference_minutes`: 64.0 min (at user-configurable 8.0 min/notice baseline across 8 unique valid notices)
  - `safety_flags_triggered`: 2 (prompt injection + `127.0.0.1` SSRF URL)
  - `opportunities_in_db`: 8 (`eligible`: 4, `needs_verification`: 2, `not_eligible`: 2)
  - `email_drafts_awaiting_approval`: 6 (`auto_sent_emails`: 0)
  - `archive_counts`: `eligible`: 4, `needs_verification`: 2, `not_eligible`: 2, `duplicates`: 1, `failed`: 1
- **Live Uvicorn Server Probe:** `GET /api/health` (`status: ok`, `worker_running: True`), `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`, `GET /api/dashboard`, and `POST /api/auth/logout` (followed by `401` on revoked token) verified with clean process termination.

## 4. External Integration Caveats

- Live Groq/OpenAI API calls, live SMTP delivery, and live IMAP mailbox polling were **not** exercised against external internet services in this environment; they were verified using mocked HTTP/IMAP clients and deterministic rules fallback.
