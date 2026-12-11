# PlacementPilot Security Model

## Core Security Boundary

All incoming placement notices (uploaded files, pasted text, inbox files, IMAP emails) are treated as **untrusted data**. Security relies on **deterministic authorization, strict schema validation, and human approval gates**, not prompt wording alone.

## Implemented Controls

1. **Tool Risk Classification (`tools.py`):**
   - `READ_ONLY`: Profile, memory, and criteria lookups.
   - `SAFE_LOCAL_WRITE`: SQLite persistence, derived CSV sync, `.ics` files, local drafts, inbox archival, in-app notifications.
   - `EXTERNAL_REQUIRES_APPROVAL`: `send_external_email` is blocked inside `ToolRegistry.execute()` whenever `authorized_external=False` and stripped from LLM-generated plans.
2. **Version- & Hash-Bound Email Approval (`automation.py`):**
   - `EmailDraft` records track `version` and SHA-256 `content_hash`.
   - `Approval` rows bind to `(draft_id, draft_version, draft_hash)`.
   - Editing a draft invalidates prior approvals and resets state to `AWAITING_APPROVAL`.
   - Duplicate dispatch (`SENT` / `EXPORTED`) is blocked.
   - Exporting `.eml` when SMTP is unconfigured never marks an opportunity `Applied`.
3. **File & MIME Validation (`security.py`, `main.py`):**
   - Upload reads are bounded at `MAX_FILE_BYTES + 1` (10 MB) returning HTTP `413`; rejects empty files.
   - Verifies magic bytes and structure (`%PDF-` for PDF, `PK\x03\x04` + `word/document.xml` for DOCX, null-byte rejection for TXT/EML).
   - `PATCH /api/emails/{id}` validates `recipient_email` via `validate_email_address` (HTTP `422` on malformed/header-injection strings).
4. **SSRF & URL Sanitization (`security.py`):**
   - `sanitize_external_url` allows only `http://` and `https://` to public hosts; rejects `javascript:`, `file://`, `localhost`, `.local`, loopback, private, and link-local IPs.
5. **Path Traversal Prevention (`automation.py`):**
   - `move_inbox_file` resolves paths and verifies `inbox_root` containment before moving files into `archive/`.
6. **Prompt-Injection Detection (`security.py`):**
   - `scan_untrusted_text` flags instruction-override, prompt-probe, exfiltration, and script/SQL payload patterns in `WorkflowRun.safety_flags`.
7. **User Authentication, API Tokens, Rate Limiting & CORS (`security.py`, `main.py`, `models.py`):**
   - Persistent `User` accounts store salted PBKDF2-HMAC-SHA256 password hashes (`310,000` iterations, constant-time verification).
   - Login and registration issue revocable server-side `UserSession` Bearer tokens (`POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/logout`). Signing out revokes the token hash in SQLite immediately.
   - All workspace, tracker, calendar, memory, email, and autopilot endpoints require an authenticated session (or `API_AUTH_TOKEN` via `X-API-Key` for headless scripts) when `REQUIRE_AUTH=true`.
   - Sliding-window rate limiter guards auth and intake endpoints (`RATE_LIMIT_PER_MINUTE`).
   - CORS restricts origins explicitly without wildcard `*` credentials.
   - Secrets (`GROQ_API_KEY`, `LLM_API_KEY`, `SMTP_PASSWORD`, `IMAP_PASSWORD`, `API_AUTH_TOKEN`) never leave the backend.
