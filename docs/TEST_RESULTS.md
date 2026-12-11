# PlacementPilot Test & Benchmark Results

**Last Verified Run:** 2026-12-11

## 1. Backend Test Suite

- **Command:** `cd backend && python -m pytest -v`
- **Result:** **19 passed, 0 failed**

| Category | Test | Verified Behavior |
|---|---|---|
| Extraction & Validation | `test_rules_extraction_and_contradictions` | Extracts company, role, batch, CGPA, backlog limit, deadline, recruiter email, source references; flags contradictory CGPA/batch lines. |
| Extraction & Validation | `test_validation_rejects_invalid_cgpa` | Rejects out-of-range CGPA (`> 10`) via Pydantic validation. |
| Extraction & Formats | `test_pdf_docx_and_eml_extraction` | Parses real PDF, DOCX, and EML payloads. |
| Security | `test_security_scanners_and_magic_validation` | Flags prompt-injection strings, blocks `127.0.0.1` & `javascript:` URLs, rejects corrupt PDF/DOCX/binary TXT magic bytes. |
| Security | `test_api_auth_and_rate_limiting` | Verifies `401`/`403`/`200` with `API_AUTH_TOKEN` and `429` sliding-window rate limit. |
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
- **Result:** **Succeeded in 922ms** (`vite v8.4.2`, 2210 modules transformed)
- **Artifacts:** `dist/index.html` (0.42 kB), `dist/assets/index-DIDEW5Jd.css` (21.67 kB), `dist/assets/index-jbEqYtni.js` (275.81 kB)

## 3. Standalone 10-Notice Benchmark Run (Isolated SQLite + Rules Mode)

- `total_staged`: 10
- `processed_success`: 8
- `duplicates_skipped`: 1
- `malformed_quarantined`: 1
- `measured_total_seconds`: 0.434s (`0.0434s` per notice average)
- `manual_total_reference_minutes`: 64.0 min (at user-configurable 8.0 min/notice baseline across 8 unique valid notices)
- `safety_flags_triggered`: 2 (prompt injection + `127.0.0.1` SSRF URL)
- `opportunities_in_db`: 8 (`eligible`: 4, `needs_verification`: 2, `not_eligible`: 2)
- `email_drafts_awaiting_approval`: 6 (`auto_sent_emails`: 0)
- `archive_counts`: `eligible`: 4, `needs_verification`: 2, `not_eligible`: 2, `duplicates`: 1, `failed`: 1

## 4. External Integration Caveats

- Live Groq/OpenAI API calls, live SMTP delivery, and live IMAP mailbox polling were **not** exercised against external internet services in this environment; they were verified using mocked HTTP/IMAP clients and deterministic rules fallback.
