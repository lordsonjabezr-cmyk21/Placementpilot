"""Autonomous background worker: atomic claiming, crash recovery, inbox watcher, optional IMAP, and due reminder sweeper."""
import asyncio
from datetime import date, datetime, timedelta, timezone
import imaplib
from pathlib import Path
import time

from sqlalchemy.orm import Session

from .agent import run_autopilot_workflow
from .automation import ensure_data_dirs, move_inbox_file, record_notification, sync_tracker_csv
from .config import settings
from .database import SessionLocal
from .extraction import ExtractionError, read_document_with_meta
from .memory import upsert_memory_record
from .models import ApplicationHistory, MemoryRecord, Opportunity, Reminder, SourceDocument, WorkflowRun
from .security import compute_sha256

SUPPORTED_EXTS = {".txt", ".pdf", ".docx", ".eml"}

worker_state: dict = {
    "running": False,
    "started_at": None,
    "last_inbox_scan_at": None,
    "last_reminder_sweep_at": None,
    "last_files_detected": 0,
    "autonomous_processed_count": 0,
    "autonomous_failed_count": 0,
    "autonomous_duplicates_count": 0,
    "last_error": None,
}


def recover_stale_claims(data_dir: Path | None = None) -> int:
    """Recover any *.processing files left behind by an interrupted worker cycle."""
    dirs = ensure_data_dirs(data_dir)
    recovered = 0
    for p in dirs["inbox"].iterdir():
        if p.is_file() and p.name.endswith(".processing"):
            original = p.with_name(p.name[: -len(".processing")])
            if not original.exists():
                p.rename(original)
                recovered += 1
    return recovered


def _claim_file(fpath: Path) -> Path | None:
    claimed = fpath.with_name(fpath.name + ".processing")
    try:
        fpath.rename(claimed)
        return claimed
    except (FileNotFoundError, PermissionError, OSError):
        return None


def poll_imap_into_inbox(db: Session | None = None, data_dir: Path | None = None) -> int:
    """If IMAP credentials are configured, fetch unseen placement emails over TLS into data/inbox."""
    if not (settings.imap_host and settings.imap_user and settings.imap_password):
        return 0
    dirs = ensure_data_dirs(data_dir)
    fetched = 0
    last_uid = 0
    if db is not None:
        cp = db.query(MemoryRecord).filter(MemoryRecord.memory_type == "checkpoint", MemoryRecord.key == "imap_last_uid").first()
        if cp and cp.value.isdigit():
            last_uid = int(cp.value)

    with imaplib.IMAP4_SSL(settings.imap_host, settings.imap_port) as mail:
        mail.login(settings.imap_user, settings.imap_password)
        mail.select(settings.imap_folder)
        status, data = mail.uid("search", None, "UNSEEN")
        if status != "OK" or not data or not data[0]:
            return 0
        highest_uid = last_uid
        for uid_bytes in data[0].split()[:10]:
            uid_num = int(uid_bytes.decode())
            if uid_num <= last_uid:
                continue
            st, msg_data = mail.uid("fetch", uid_bytes, "(RFC822)")
            if st == "OK" and msg_data and isinstance(msg_data[0], tuple):
                raw_bytes = msg_data[0][1]
                target = dirs["inbox"] / f"imap-uid-{uid_num}.eml"
                if not target.exists():
                    target.write_bytes(raw_bytes)
                    fetched += 1
                highest_uid = max(highest_uid, uid_num)
        if db is not None and highest_uid > last_uid:
            upsert_memory_record(
                db,
                memory_type="checkpoint",
                key="imap_last_uid",
                value=str(highest_uid),
                provenance="imap_poller",
                editable=False,
            )
    return fetched


async def scan_inbox_once(db: Session, data_dir: Path | None = None) -> dict:
    """Atomically claim and process all supported notice files currently waiting in data/inbox/."""
    recover_stale_claims(data_dir=data_dir)
    dirs = ensure_data_dirs(data_dir)
    inbox = dirs["inbox"]
    candidates = sorted(p for p in inbox.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS)
    worker_state["last_files_detected"] = len(candidates)

    processed = 0
    duplicates_skipped = 0
    failed = 0
    run_ids: list[int] = []

    for fpath in candidates:
        orig_name = fpath.name
        claimed = _claim_file(fpath)
        if not claimed:
            continue
        try:
            content = claimed.read_bytes()
            text, _, mime_type = read_document_with_meta(orig_name, content)
            if len(text.strip()) < 20:
                raise ExtractionError("No readable placement text found in document.")
            outcome = await run_autopilot_workflow(
                text=text,
                source_name=orig_name,
                db=db,
                trigger="background_inbox",
                inbox_file_path=claimed,
                data_dir=data_dir,
                mime_type=mime_type,
                file_size=len(content),
                raw_bytes=content,
            )
            if outcome.get("duplicate_skipped"):
                duplicates_skipped += 1
                worker_state["autonomous_duplicates_count"] += 1
                run_ids.append(outcome["run"].id)
            elif "error" in outcome:
                failed += 1
                worker_state["autonomous_failed_count"] += 1
                run_ids.append(outcome["run_id"])
            else:
                processed += 1
                run_ids.append(outcome["run"].id)
                worker_state["autonomous_processed_count"] += 1
        except Exception as exc:
            failed += 1
            worker_state["autonomous_failed_count"] += 1
            raw = claimed.read_bytes() if claimed.exists() else b""
            moved = move_inbox_file(claimed, "failed", data_dir=data_dir) if claimed.exists() else None
            content_hash = compute_sha256(raw or orig_name)
            doc = db.query(SourceDocument).filter(SourceDocument.content_hash == content_hash).first()
            if not doc:
                doc = SourceDocument(
                    content_hash=content_hash,
                    filename=orig_name,
                    mime_type="application/octet-stream",
                    file_size=len(raw),
                    source_channel="inbox",
                    status="failed",
                    retry_count=1,
                    error_message=str(exc),
                    archived_path=moved,
                )
                db.add(doc)
                db.flush()
            else:
                doc.status = "failed"
                doc.retry_count = (doc.retry_count or 0) + 1
                doc.error_message = str(exc)
                doc.archived_path = moved

            run = WorkflowRun(
                source_document_id=doc.id,
                source_name=orig_name,
                trigger="background_inbox",
                status="failed",
                observed_summary=f"Received malformed/unreadable file {orig_name} in inbox.",
                understood_summary="Document validation or parsing failed.",
                decision_summary="Quarantined file to archive/failed/.",
                actions=[f"Quarantined failed file to archive/failed/{Path(moved).name}"] if moved else [],
                failures=[str(exc)],
                routing_decisions=[
                    {
                        "artifact": "Malformed notice file",
                        "destination": f"data/archive/failed/{Path(moved).name}" if moved else "failed",
                        "recipient": "failed quarantine",
                        "reason": str(exc)[:120],
                    }
                ],
                metrics={"opportunities_extracted": 0, "files_moved": int(bool(moved))},
                duration_seconds=0.0,
            )
            db.add(run)
            db.commit()
            db.refresh(run)
            run_ids.append(run.id)

    worker_state["last_inbox_scan_at"] = datetime.now(timezone.utc).isoformat()
    return {
        "processed": processed,
        "duplicates_skipped": duplicates_skipped,
        "failed": failed,
        "run_ids": run_ids,
    }


async def sweep_reminders_and_deadlines(db: Session, data_dir: Path | None = None) -> dict:
    """Mark overdue opportunities and dispatch notifications for due reminders with retry backoff."""
    today = date.today()
    now = datetime.now(timezone.utc)
    overdue_marked = 0
    terminal_or_active = {"Applied", "Assessment Pending", "Interview", "Selected", "Rejected", "Deadline Missed"}
    for opp in db.query(Opportunity).all():
        if opp.deadline and opp.deadline < today and opp.application_status not in terminal_or_active:
            old_status = opp.application_status
            opp.application_status = "Deadline Missed"
            db.add(
                ApplicationHistory(
                    opportunity_id=opp.id,
                    event_type="deadline_missed",
                    old_status=old_status,
                    new_status="Deadline Missed",
                    actor="background_worker",
                    details=f"Deadline {opp.deadline.isoformat()} passed without Applied/terminal status.",
                )
            )
            overdue_marked += 1

    due_notified = 0
    due_rows = (
        db.query(Reminder)
        .join(Opportunity)
        .filter(Reminder.remind_on <= today, Reminder.completed.is_(False), Reminder.notified.is_(False))
        .all()
    )
    for rem in due_rows:
        if rem.next_retry_at and rem.next_retry_at.replace(tzinfo=timezone.utc) > now:
            continue
        try:
            await record_notification(
                title=f"Reminder due: {rem.opportunity.company}",
                message=f"{rem.label} (Role: {rem.opportunity.role})",
                level="high",
                recipient="student",
                opportunity_id=rem.opportunity_id,
                db=db,
                data_dir=data_dir,
            )
            rem.notified = True
            rem.last_error = None
            due_notified += 1
        except Exception as exc:
            db.rollback()
            rem.retry_count = (rem.retry_count or 0) + 1
            rem.last_error = str(exc)
            rem.next_retry_at = now + timedelta(minutes=min(60, 2 ** rem.retry_count))

    if overdue_marked or due_notified or due_rows:
        db.commit()
        if overdue_marked:
            sync_tracker_csv(db, data_dir=data_dir)

    worker_state["last_reminder_sweep_at"] = now.isoformat()
    return {"overdue_marked": overdue_marked, "due_reminders_notified": due_notified}


async def run_background_cycle(db: Session | None = None, data_dir: Path | None = None) -> dict:
    owns_db = db is None
    session = db or SessionLocal()
    try:
        try:
            poll_imap_into_inbox(db=session, data_dir=data_dir)
        except Exception as exc:
            worker_state["last_error"] = f"IMAP poll error: {exc}"
        inbox_res = await scan_inbox_once(session, data_dir=data_dir)
        sweep_res = await sweep_reminders_and_deadlines(session, data_dir=data_dir)
        worker_state["last_error"] = None
        return {**inbox_res, **sweep_res}
    finally:
        if owns_db:
            session.close()


async def background_autopilot_loop():
    recover_stale_claims()
    worker_state["running"] = True
    worker_state["started_at"] = datetime.now(timezone.utc).isoformat()
    try:
        while True:
            try:
                await run_background_cycle()
            except Exception as exc:
                worker_state["last_error"] = str(exc)
            await asyncio.sleep(max(2, settings.inbox_watch_seconds))
    finally:
        worker_state["running"] = False
