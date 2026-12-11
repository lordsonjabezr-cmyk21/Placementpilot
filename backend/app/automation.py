import csv
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import smtplib

from .config import settings
from .models import ApplicationHistory, Approval, EmailDraft, Notification, Opportunity, Reminder, StudentProfile
from .security import validate_email_address

STATUSES = [
    "New",
    "Eligible",
    "Applied",
    "Assessment Pending",
    "Interview",
    "Selected",
    "Rejected",
    "Deadline Missed",
]


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "item").lower()).strip("-")
    return cleaned[:40] or "item"


def compute_draft_hash(recipient_email: str | None, subject: str, body: str) -> str:
    payload = f"{(recipient_email or '').strip()}\n{subject}\n{body}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def ensure_data_dirs(data_dir: Path | None = None) -> dict[str, Path]:
    root = (data_dir or settings.resolved_data_dir).resolve()
    dirs = {
        "root": root,
        "inbox": root / "inbox",
        "archive_eligible": root / "archive" / "eligible",
        "archive_needs_verification": root / "archive" / "needs_verification",
        "archive_not_eligible": root / "archive" / "not_eligible",
        "archive_failed": root / "archive" / "failed",
        "archive_duplicates": root / "archive" / "duplicates",
        "tracker": root / "tracker",
        "calendar": root / "calendar",
        "sent_emails": root / "outbox" / "sent_emails",
        "notifications": root / "notifications",
        "reports": root / "reports",
    }
    for p in dirs.values():
        p.mkdir(parents=True, exist_ok=True)
    return dirs


def create_reminders(db, opportunity: Opportunity, offsets=(7, 3, 1)) -> int:
    if not opportunity.deadline:
        return 0
    made = 0
    for days in offsets:
        remind_on = opportunity.deadline - timedelta(days=days)
        if remind_on < date.today():
            continue
        exists = db.query(Reminder).filter_by(opportunity_id=opportunity.id, remind_on=remind_on).first()
        if not exists:
            db.add(
                Reminder(
                    opportunity_id=opportunity.id,
                    remind_on=remind_on,
                    label=f"{opportunity.company}: deadline in {days} day(s)",
                )
            )
            made += 1
    db.commit()
    return made


def create_verification_reminder(db, opportunity: Opportunity) -> int:
    today = date.today()
    exists = db.query(Reminder).filter_by(opportunity_id=opportunity.id, remind_on=today).first()
    if exists:
        return 0
    db.add(
        Reminder(
            opportunity_id=opportunity.id,
            remind_on=today,
            label=f"{opportunity.company}: verify missing eligibility details",
        )
    )
    db.commit()
    return 1


def draft_email(
    opportunity: Opportunity,
    profile: StudentProfile | None,
    eligibility_status: str = "Eligible",
    reasons: list[str] | None = None,
) -> tuple[str, str]:
    student = "the applicant"
    if profile:
        student = profile.degree or "the applicant"
        if profile.department:
            student += f" ({profile.department})"
    skills = ", ".join((profile.technical_skills or [])[:5]) if profile else ""
    docs = ", ".join(opportunity.required_documents or [])

    if eligibility_status == "Needs verification":
        subject = f"Eligibility Clarification for {opportunity.role} – {opportunity.company}"
        gaps = "\n".join(f"- {r}" for r in (reasons or ["Confirm stated eligibility criteria."]))
        body = (
            f"Dear Placement / Hiring Team,\n\n"
            f"I am interested in the {opportunity.role} opportunity at {opportunity.company} as a {student} candidate. "
            f"Before submitting my application, could you please clarify the following criteria from the notice?\n\n"
            f"{gaps}\n\n"
            f"Thank you for your guidance.\n\nRegards,\n[Your Name]\n[Roll Number / Batch] | [Phone Number]"
        )
        return subject, body

    subject = f"Application for {opportunity.role} – {opportunity.company}"
    body = (
        f"Dear Hiring Team,\n\nI am writing to express my interest in the {opportunity.role} opportunity at {opportunity.company}. "
        f"I am pursuing {student}."
        + (f" My relevant technical skills include {skills}." if skills else "")
        + (
            f" I have prepared the required documents ({docs}) and attached my resume for your consideration."
            if docs
            else "\n\nI would appreciate the opportunity to discuss how my background aligns with the role. I have attached my resume for your consideration."
        )
        + "\n\nThank you for your time and consideration.\n\nRegards,\n[Your Name]\n[Phone Number] | [Email Address]"
    )
    return subject, body


def _ics_event_lines(opportunity: Opportunity) -> list[str]:
    deadline = opportunity.deadline
    if not deadline:
        raise ValueError("This opportunity has no confirmed deadline.")
    start = deadline.strftime("%Y%m%d")
    uid = f"placementpilot-{opportunity.id}@local"
    summary = f"Application deadline: {opportunity.company} – {opportunity.role}".replace(",", "\\,").replace(";", "\\;")
    description = (opportunity.application_url or "Review the placement opportunity").replace(",", "\\,").replace(";", "\\;")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{stamp}",
        f"DTSTART;VALUE=DATE:{start}",
        f"DTEND;VALUE=DATE:{(deadline + timedelta(days=1)).strftime('%Y%m%d')}",
        f"SUMMARY:{summary}",
        f"DESCRIPTION:{description}",
        "END:VEVENT",
    ]


def calendar_ics(opportunity: Opportunity) -> str:
    return "\r\n".join(
        ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//PlacementPilot//EN", "CALSCALE:GREGORIAN"]
        + _ics_event_lines(opportunity)
        + ["END:VCALENDAR", ""]
    )


def build_calendar_feed(opportunities: list[Opportunity]) -> str:
    events: list[str] = []
    for opp in opportunities:
        if opp.deadline and opp.routed_bucket != "not_eligible":
            events.extend(_ics_event_lines(opp))
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//PlacementPilot//EN",
            "CALSCALE:GREGORIAN",
            "X-WR-CALNAME:PlacementPilot Deadlines",
        ]
        + events
        + ["END:VCALENDAR", ""]
    )


def write_ics_file(opportunity: Opportunity, data_dir: Path | None = None) -> str:
    dirs = ensure_data_dirs(data_dir)
    filename = f"placement-{opportunity.id}-{_slug(opportunity.company)}.ics"
    target = dirs["calendar"] / filename
    target.write_text(calendar_ics(opportunity), encoding="utf-8")
    return filename


def sync_tracker_csv(db, data_dir: Path | None = None) -> str:
    dirs = ensure_data_dirs(data_dir)
    csv_path = dirs["tracker"] / "placement_tracker.csv"
    tmp_path = dirs["tracker"] / f"placement_tracker.{os.getpid()}.tmp"
    rows = db.query(Opportunity).order_by(Opportunity.created_at.desc()).all()
    headers = [
        "ID",
        "Company",
        "Role",
        "Eligibility",
        "Match Score",
        "Evidence Completeness",
        "Routed Bucket",
        "Application Status",
        "Deadline",
        "Location",
        "Salary",
        "Recruiter Email",
        "Application URL",
        "Skill Gaps",
        "Source",
        "Notes",
    ]
    with tmp_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        for o in rows:
            writer.writerow(
                [
                    o.id,
                    o.company,
                    o.role,
                    o.eligibility_status,
                    o.match_score,
                    o.evidence_completeness,
                    o.routed_bucket,
                    o.application_status,
                    o.deadline.isoformat() if o.deadline else "",
                    o.location or "",
                    o.salary or "",
                    o.recruiter_email or "",
                    o.application_url or "",
                    "; ".join(o.skill_gaps or []),
                    o.source_name or "",
                    o.notes or "",
                ]
            )
    os.replace(tmp_path, csv_path)
    return str(csv_path)


def move_inbox_file(source_path: Path, bucket: str, data_dir: Path | None = None) -> str:
    dirs = ensure_data_dirs(data_dir)
    inbox_root = dirs["inbox"].resolve()
    resolved_src = source_path.resolve()
    if inbox_root not in resolved_src.parents:
        raise ValueError("Refusing to move file outside watched inbox directory.")
    bucket_key = {
        "eligible": "archive_eligible",
        "needs_verification": "archive_needs_verification",
        "not_eligible": "archive_not_eligible",
        "failed": "archive_failed",
        "duplicates": "archive_duplicates",
    }.get(bucket, "archive_needs_verification")
    dest_dir = dirs[bucket_key].resolve()
    raw_name = Path(resolved_src.name).name
    if raw_name.endswith(".processing"):
        raw_name = raw_name[: -len(".processing")]
    dest = dest_dir / raw_name
    if dest.exists():
        stem = dest.stem
        suffix = dest.suffix
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        dest = dest_dir / f"{stem}-{stamp}{suffix}"
    shutil.move(str(resolved_src), str(dest))
    return str(dest)


async def record_notification(
    title: str,
    message: str,
    level: str = "info",
    recipient: str = "student",
    opportunity_id: int | None = None,
    db=None,
    data_dir: Path | None = None,
) -> dict:
    dirs = ensure_data_dirs(data_dir)
    outbox = dirs["notifications"] / "outbox.jsonl"
    channel = "in_app"
    webhook_ok = False

    if settings.notify_webhook_url:
        try:
            import httpx

            async with httpx.AsyncClient(timeout=8) as client:
                resp = await client.post(
                    settings.notify_webhook_url,
                    json={
                        "content": f"**[{level.upper()}] {title}**\n{message}",
                        "text": f"[{level.upper()}] {title}: {message}",
                    },
                )
                webhook_ok = resp.is_success
                if webhook_ok:
                    channel = "in_app+webhook"
        except Exception:
            webhook_ok = False

    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "opportunity_id": opportunity_id,
        "recipient": recipient,
        "level": level,
        "title": title,
        "message": message,
        "channel": channel,
        "webhook_dispatched": webhook_ok,
    }
    with outbox.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")

    if db is not None:
        db.add(
            Notification(
                opportunity_id=opportunity_id,
                title=title[:255],
                message=message,
                level=level[:20],
                recipient=recipient[:100],
                channel=channel,
                dispatched=True,
            )
        )
        db.commit()
    return entry


def approve_email_draft(draft: EmailDraft, db, decided_by: str = "student", reason: str = "Explicit student authorization") -> Approval:
    if draft.delivery_status in ("SENT", "EXPORTED"):
        raise ValueError(f"Draft #{draft.id} has already been finalized ({draft.delivery_status}).")
    current_hash = compute_draft_hash(draft.recipient_email, draft.subject, draft.body)
    draft.content_hash = current_hash
    now = datetime.now(timezone.utc)
    for existing in draft.approvals:
        if existing.invalidated_at is None and existing.draft_version == draft.version and existing.draft_hash == current_hash:
            return existing
        if existing.invalidated_at is None:
            existing.invalidated_at = now
            existing.decision = "REVOKED"

    approval = Approval(
        draft_id=draft.id,
        draft_version=draft.version,
        draft_hash=current_hash,
        decision="APPROVED",
        decided_by=decided_by,
        reason=reason,
        decided_at=now,
    )
    db.add(approval)
    draft.approved = True
    draft.approved_at = now
    draft.delivery_status = "APPROVED"
    db.commit()
    db.refresh(approval)
    return approval


def invalidate_draft_approvals(draft: EmailDraft, db) -> None:
    now = datetime.now(timezone.utc)
    for app_row in draft.approvals:
        if app_row.invalidated_at is None:
            app_row.invalidated_at = now
            app_row.decision = "REVOKED"
    draft.approved = False
    draft.approved_at = None
    draft.version = (draft.version or 1) + 1
    draft.content_hash = compute_draft_hash(draft.recipient_email, draft.subject, draft.body)
    draft.delivery_status = "AWAITING_APPROVAL"
    db.commit()


def dispatch_approved_email(
    draft: EmailDraft,
    opportunity: Opportunity,
    db,
    recipient_override: str | None = None,
    data_dir: Path | None = None,
) -> dict:
    """Enforce version/hash-bound approval, prevent duplicates, and send via SMTP or export .eml."""
    if draft.delivery_status in ("SENT", "EXPORTED"):
        raise ValueError(f"Duplicate dispatch blocked: draft #{draft.id} already {draft.delivery_status}.")
    if draft.delivery_status != "APPROVED" or not draft.approved:
        raise ValueError("Explicit approval matching the current draft version is required before dispatch.")

    if recipient_override is not None:
        cleaned_override = validate_email_address(recipient_override)
        if recipient_override.strip() and not cleaned_override:
            raise ValueError("Invalid recipient email address format.")
        draft.recipient_email = cleaned_override

    current_hash = compute_draft_hash(draft.recipient_email, draft.subject, draft.body)
    valid_approval = (
        db.query(Approval)
        .filter(
            Approval.draft_id == draft.id,
            Approval.draft_version == draft.version,
            Approval.draft_hash == current_hash,
            Approval.decision == "APPROVED",
            Approval.invalidated_at.is_(None),
        )
        .first()
    )
    if not valid_approval:
        raise ValueError("Approval is missing or invalidated by an edit. Re-approve the draft before dispatching.")

    recipient = validate_email_address(draft.recipient_email or opportunity.recruiter_email)
    draft.delivery_status = "SENDING"
    draft.last_error = None
    db.commit()

    msg = EmailMessage()
    msg["Subject"] = draft.subject
    msg["From"] = settings.smtp_from or settings.smtp_user or "student@placementpilot.local"
    msg["To"] = recipient or "undisclosed-recipient@pending.local"
    msg.set_content(draft.body)

    now = datetime.now(timezone.utc)
    if settings.smtp_host:
        if not recipient:
            draft.delivery_status = "FAILED"
            draft.last_error = "Cannot send via SMTP without a valid recipient email address."
            db.commit()
            raise ValueError(draft.last_error)
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                server.starttls()
                if settings.smtp_user and settings.smtp_password:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
            draft.delivery_status = "SENT"
            draft.sent_at = now
            db.add(
                ApplicationHistory(
                    opportunity_id=opportunity.id,
                    event_type="email_sent",
                    old_status=opportunity.application_status,
                    new_status=opportunity.application_status,
                    actor="student_approved",
                    details=f"Verified SMTP delivery to {recipient} (draft #{draft.id} v{draft.version}).",
                )
            )
            db.commit()
            return {"delivery_status": "SENT", "recipient": recipient, "artifact": None}
        except Exception as exc:
            draft.delivery_status = "FAILED"
            draft.last_error = str(exc)
            db.commit()
            raise RuntimeError(f"SMTP delivery failed: {exc}") from exc

    dirs = ensure_data_dirs(data_dir)
    eml_name = f"email-{draft.id}-v{draft.version}-{_slug(opportunity.company)}.eml"
    eml_path = dirs["sent_emails"] / eml_name
    eml_path.write_bytes(msg.as_bytes())
    draft.delivery_status = "EXPORTED"
    draft.artifact_path = str(eml_path)
    draft.sent_at = now
    db.add(
        ApplicationHistory(
            opportunity_id=opportunity.id,
            event_type="email_exported",
            old_status=opportunity.application_status,
            new_status=opportunity.application_status,
            actor="student_approved",
            details=f"Exported .eml draft #{draft.id} v{draft.version} (SMTP not configured; not sent externally).",
        )
    )
    db.commit()
    return {"delivery_status": "EXPORTED", "recipient": recipient or "unassigned", "artifact": str(eml_path)}
