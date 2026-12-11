# PlacementPilot — 3-Minute Hackathon Demo Script

## 0:00–0:20 | Problem & Autopilot Loop
“Students receive placement notices across portals, PDFs, Word docs, and emails, then manually check eligibility, update spreadsheets, schedule reminders, and draft outreach. PlacementPilot runs autonomously in the background: **Observe → Understand → Plan → Act → Verify → Remember → Report**.”

## 0:20–0:45 | Student Profile & Memory
Open **Student Profile & Memory** and save the demo profile (`B.Tech`, `Information Technology`, `2027`, `8.0` CGPA, `0` active backlogs, skills `Python, Java, SQL, Git, Linux, Cybersecurity, Networking`, preferred roles `Software Engineer, Cybersecurity Analyst`). Show persistent `MemoryRecord` entries.

## 0:45–1:25 | Autonomous 10-Notice Benchmark & Routing
Open **Placement Inbox** (or **Dashboard**) and click **Run 10-Notice Benchmark**.
Show how the background worker atomically claims and routes all 10 notices:
- **Eligible** (Northstar, Sentinel, CyberShield, InternalOps): `.ics` written, 7/3/1 reminders scheduled, application drafts queued (`AWAITING_APPROVAL`), high-priority alerts sent, files moved to `archive/eligible/`.
- **Needs Verification** (Apex Cloud missing CGPA, Horizon missing batch): verification reminders & clarification drafts created, files moved to `archive/needs_verification/`.
- **Not Eligible** (Quantum M.Tech, Legacy 2025): disqualifying reasons logged, `.ics` & email drafts skipped, files moved to `archive/not_eligible/`.
- **Safety & Reliability:** Duplicate notice skipped via SHA-256; corrupt PDF quarantined to `archive/failed/`; prompt-injection & `127.0.0.1` SSRF URL flagged in `safety_flags`.

## 1:25–1:55 | Eligibility, Tracker & Calendar
- Open **Eligibility Analysis** to show matched/failed/missing criteria, evidence completeness, and source snippets.
- Open **Application Tracker** and download `placement_tracker.csv`.
- Open **Reminders & Calendar** and download the combined `.ics` feed.

## 1:55–2:25 | Version-Bound Email Approval Gate
Open **Email Approval Center**. Show `AWAITING_APPROVAL`. Click **Approve**, then demonstrate that editing invalidates approval (`v1 -> v2`). Re-approve and click **Export .eml** (or **Send via SMTP** if configured). Note that `.eml` export never falsely marks the application `Applied`.

## 2:25–3:00 | Trace & Measured Value
Open **Agent Activity & Trace** to inspect planned steps and `ToolRegistry` execution logs. Return to **Dashboard** to show measured processing time vs. the configurable manual baseline.
