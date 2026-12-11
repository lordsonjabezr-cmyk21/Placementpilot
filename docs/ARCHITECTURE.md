# PlacementPilot Architecture

## Execution Pipeline

```text
  [Interactive Upload / Text] OR [Autonomous Inbox Watcher / Optional IMAP]
                                    |
                                    v
                     Document Normalization & SHA-256 Hashing
                       (Magic bytes + MIME + size check)
                                    |
                                    v
                  AI / Rules Extraction + Untrusted Text Scan
                  (Pydantic ExtractedJobSchema + contradictions)
                                    |
                                    v
                     Student Context & Persistent Memory
           (StudentProfile + Opportunity history + MemoryRecord)
                                    |
                                    v
                  Deterministic Eligibility & Fit Analysis
          (ELIGIBLE / NOT_ELIGIBLE / NEEDS_VERIFICATION + completeness)
                                    |
                                    v
                 Plan-and-Execute Agent (LLM or Deterministic)
                   (Produces ExecutionPlanSchema step list)
                                    |
                                    v
                Typed ToolRegistry (Pydantic I/O + Risk Tiers)
            [READ_ONLY] -> [SAFE_LOCAL_WRITE] -> [EXTERNAL BLOCKED]
                                    |
                    +---------------+---------------+
                    |               |               |
                    v               v               v
             Route: ELIGIBLE   NEEDS_VERIF    NOT_ELIGIBLE
             - DB + CSV        - DB + CSV     - DB + CSV
             - .ics + 7/3/1    - .ics + verify - No .ics/email
             - App draft       - Clarify draft - Low-noise alert
             - High alert      - Normal alert  - Archive file
                    |
                    v
           Human Approval Gate (Email Approval Center)
        AWAITING_APPROVAL -> APPROVED -> SENDING -> SENT / EXPORTED
```

## Database Schema (SQLAlchemy + SQLite)

- `StudentProfile`: Degree, department, graduation year, CGPA, active backlogs, technical skills, preferred roles/locations.
- `SourceDocument`: SHA-256 content hash, filename, MIME type, size, ingestion channel, processing status, retry count, archived path.
- `Opportunity`: Canonical job record keyed by `(company, role, deadline)` with criteria breakdown, skill gaps, evidence completeness, contradictions, and source references.
- `WorkflowRun` (`WorkflowExecution`), `WorkflowStep`, `ToolExecution`: Relational audit trail of observations, understanding, decisions, planned steps, and individual tool invocations.
- `Reminder`: Persistent scheduled reminders with `notified`, `retry_count`, `last_error`, and `next_retry_at`.
- `EmailDraft` & `Approval`: Versioned drafts with `content_hash` and approval binding; edits invalidate prior approvals.
- `MemoryRecord`: Inspectable, editable, deletable memory store (`preference`, `company_history`, `skill_insight`, `user_decision`, `checkpoint`).
- `Notification` & `ApplicationHistory`: Persistent notification log and opportunity status transition audit trail.
