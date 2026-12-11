import asyncio
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .agent import run_autopilot_workflow
from .automation import (
    approve_email_draft,
    build_calendar_feed,
    calendar_ics,
    dispatch_approved_email,
    ensure_data_dirs,
    invalidate_draft_approvals,
    sync_tracker_csv,
)
from .benchmark import run_ten_notice_benchmark
from .config import settings
from .database import get_db, init_db
from .extraction import ExtractionError, read_document_with_meta
from .memory import get_manual_baseline, save_manual_baseline, sync_profile_memories
from .models import (
    ApplicationHistory,
    Approval,
    EmailDraft,
    MemoryRecord,
    Notification,
    Opportunity,
    Reminder,
    SourceDocument,
    StudentProfile,
    User,
    UserSession,
    WorkflowRun,
)
from .schemas import (
    AuthResponse,
    EmailUpdateIn,
    LoginIn,
    ManualBaselineIn,
    MemoryRecordIn,
    MemoryRecordOut,
    MemoryRecordUpdateIn,
    OpportunityOut,
    OpportunityUpdate,
    ProcessTextIn,
    ProfileIn,
    RegisterIn,
    UserOut,
)
from .security import (
    MAX_FILE_BYTES,
    compute_sha256,
    create_session_token,
    enforce_rate_limit,
    extract_bearer_token,
    hash_password,
    require_api_auth,
    validate_email_address,
    verify_password,
)
from .worker import SUPPORTED_EXTS, background_autopilot_loop, run_background_cycle, worker_state


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    ensure_data_dirs()
    task = asyncio.create_task(background_autopilot_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(
    title="PlacementPilot API",
    version="2.1.0",
    description="Autonomous college placement workflow autopilot",
    lifespan=lifespan,
)

allowed_origins = list({settings.frontend_origin, "http://localhost:5173", "http://127.0.0.1:5173"})
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-API-Key"],
)


@app.get("/api/health")
def health():
    provider = settings.llm_provider.lower()
    active_llm = provider if (provider == "rules" or settings.active_api_key) else f"rules ({provider} key missing)"
    dirs = ensure_data_dirs()
    return {
        "status": "ok",
        "llm_provider": active_llm,
        "active_model": settings.active_model if settings.active_api_key else "rules",
        "worker_running": worker_state["running"],
        "inbox_dir": str(dirs["inbox"]),
        "auth_enabled": settings.require_auth or bool(settings.api_auth_token),
    }


@app.get("/api/auth/status")
def auth_status(db: Session = Depends(get_db)):
    return {
        "has_users": db.query(User).count() > 0,
        "auth_required": settings.require_auth or bool(settings.api_auth_token),
    }


@app.post("/api/auth/register", response_model=AuthResponse, dependencies=[Depends(enforce_rate_limit)])
def register(payload: RegisterIn, db: Session = Depends(get_db)):
    email = validate_email_address(payload.email)
    if not email:
        raise HTTPException(422, "Please provide a valid email address.")
    normalized_email = email.lower()
    if db.query(User).filter(User.email == normalized_email).first():
        raise HTTPException(409, "An account with this email already exists.")

    user = User(
        name=payload.name.strip(),
        email=normalized_email,
        password_hash=hash_password(payload.password),
        role="student",
        is_active=True,
    )
    db.add(user)
    db.flush()

    raw_token, token_hash = create_session_token()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.session_ttl_hours)
    sess = UserSession(user_id=user.id, token_hash=token_hash, expires_at=expires_at)
    db.add(sess)
    db.commit()
    db.refresh(user)
    return AuthResponse(token=raw_token, expires_at=expires_at, user=UserOut.model_validate(user))


@app.post("/api/auth/login", response_model=AuthResponse, dependencies=[Depends(enforce_rate_limit)])
def login(payload: LoginIn, db: Session = Depends(get_db)):
    normalized_email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == normalized_email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password.")
    if not user.is_active:
        raise HTTPException(403, "Account is disabled.")

    raw_token, token_hash = create_session_token()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.session_ttl_hours)
    sess = UserSession(user_id=user.id, token_hash=token_hash, expires_at=expires_at)
    db.add(sess)
    db.commit()
    return AuthResponse(token=raw_token, expires_at=expires_at, user=UserOut.model_validate(user))


@app.get("/api/auth/me", response_model=UserOut)
def auth_me(current_user=Depends(require_api_auth)):
    if not isinstance(current_user, User):
        raise HTTPException(401, "User session required.")
    return UserOut.model_validate(current_user)


@app.post("/api/auth/logout")
def logout(
    authorization: str | None = Header(default=None),
    current_user=Depends(require_api_auth),
    db: Session = Depends(get_db),
):
    bearer = extract_bearer_token(authorization)
    if bearer:
        token_hash = compute_sha256(bearer)
        sess = db.query(UserSession).filter(UserSession.token_hash == token_hash, UserSession.revoked_at.is_(None)).first()
        if sess:
            sess.revoked_at = datetime.now(timezone.utc)
            db.commit()
    return {"signed_out": True}


@app.get("/api/settings", dependencies=[Depends(require_api_auth)])
def get_settings_status():
    """Expose sanitized integration status (never exposing API keys or passwords)."""
    dirs = ensure_data_dirs()
    return {
        "llm_provider": settings.llm_provider,
        "llm_configured": bool(settings.active_api_key),
        "active_model": settings.active_model if settings.active_api_key else "rules",
        "smtp_configured": bool(settings.smtp_host),
        "imap_configured": bool(settings.imap_host and settings.imap_user and settings.imap_password),
        "webhook_configured": bool(settings.notify_webhook_url),
        "auth_enabled": settings.require_auth or bool(settings.api_auth_token),
        "inbox_watch_seconds": settings.inbox_watch_seconds,
        "reminder_days": settings.reminder_days,
        "data_dir": str(dirs["root"]),
    }


@app.get("/api/profile", dependencies=[Depends(require_api_auth)])
def get_profile(db: Session = Depends(get_db)):
    p = db.query(StudentProfile).first()
    return p or {
        "degree": "",
        "department": "",
        "graduation_year": None,
        "cgpa": None,
        "active_backlogs": 0,
        "technical_skills": [],
        "preferred_roles": [],
        "preferred_locations": [],
    }


@app.put("/api/profile", dependencies=[Depends(require_api_auth)])
def save_profile(payload: ProfileIn, db: Session = Depends(get_db)):
    p = db.query(StudentProfile).first()
    if not p:
        p = StudentProfile(id=1)
        db.add(p)
    for k, v in payload.model_dump().items():
        setattr(p, k, v)
    db.commit()
    db.refresh(p)
    sync_profile_memories(db, p)
    return p


def _format_process_response(outcome: dict, db: Session) -> dict:
    if "error" in outcome:
        raise HTTPException(
            422,
            detail={
                "message": "Could not confidently identify both company and role. Add those details to the notice and try again.",
                "extracted": outcome.get("extracted", {}),
                "run_id": outcome.get("run_id"),
            },
        )
    run: WorkflowRun = outcome["run"]
    opp: Opportunity = outcome["opportunity"]
    draft: EmailDraft | None = outcome["email_draft"]
    elapsed = outcome["elapsed"]
    baseline = get_manual_baseline(db)
    manual_min = baseline["total_minutes"]
    return {
        "opportunity": OpportunityOut.model_validate(opp),
        "email_draft": (
            {
                "id": draft.id,
                "recipient_email": draft.recipient_email,
                "subject": draft.subject,
                "body": draft.body,
                "version": draft.version,
                "delivery_status": draft.delivery_status,
            }
            if draft
            else None
        ),
        "report": {
            "run_id": run.id,
            "trigger": run.trigger,
            "status": run.status,
            "observed_summary": run.observed_summary,
            "understood_summary": run.understood_summary,
            "decision_summary": run.decision_summary,
            "plan": run.plan,
            "tool_calls": run.tool_calls,
            "routing_decisions": run.routing_decisions,
            "safety_flags": run.safety_flags,
            "memory_notes": run.memory_notes,
            "actions": run.actions,
            "failures": run.failures,
            "metrics": run.metrics,
            "processing_seconds": elapsed,
            "manual_time_estimate_minutes": manual_min,
            "time_saved_estimate_minutes": max(0, round(manual_min - elapsed / 60, 2)),
            "estimate_note": f"Reference baseline ({manual_min} min/notice across 6 manual steps) is configurable in Settings; compute runtime is measured directly.",
        },
    }


@app.post("/api/process/text", dependencies=[Depends(enforce_rate_limit), Depends(require_api_auth)])
async def process_text(payload: ProcessTextIn, db: Session = Depends(get_db)):
    outcome = await run_autopilot_workflow(payload.text, payload.source_name, db, trigger="manual_text")
    return _format_process_response(outcome, db)


@app.post("/api/process/upload", dependencies=[Depends(enforce_rate_limit), Depends(require_api_auth)])
async def process_upload(file: UploadFile = File(...), db: Session = Depends(get_db)):
    content = await file.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(413, "File exceeds 10 MB limit.")
    try:
        text, _, mime_type = read_document_with_meta(file.filename or "upload.txt", content)
    except ExtractionError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(400, str(e))
    if len(text.strip()) < 20:
        raise HTTPException(422, "No readable placement text found in the document.")
    outcome = await run_autopilot_workflow(
        text,
        file.filename or "Uploaded document",
        db,
        trigger="manual_upload",
        mime_type=mime_type,
        file_size=len(content),
        raw_bytes=content,
    )
    return _format_process_response(outcome, db)


@app.get("/api/opportunities", response_model=list[OpportunityOut], dependencies=[Depends(require_api_auth)])
def list_opportunities(q: str | None = None, status: str | None = None, db: Session = Depends(get_db)):
    query = db.query(Opportunity)
    if q:
        query = query.filter((Opportunity.company.ilike(f"%{q}%")) | (Opportunity.role.ilike(f"%{q}%")))
    if status:
        query = query.filter(Opportunity.application_status == status)
    return query.order_by(Opportunity.created_at.desc()).all()


@app.get("/api/opportunities/{opp_id}/history", dependencies=[Depends(require_api_auth)])
def opportunity_history(opp_id: int, db: Session = Depends(get_db)):
    opp = db.get(Opportunity, opp_id)
    if not opp:
        raise HTTPException(404, "Opportunity not found")
    rows = db.query(ApplicationHistory).filter(ApplicationHistory.opportunity_id == opp_id).order_by(ApplicationHistory.created_at.desc()).all()
    return [
        {
            "id": h.id,
            "event_type": h.event_type,
            "old_status": h.old_status,
            "new_status": h.new_status,
            "actor": h.actor,
            "details": h.details,
            "created_at": h.created_at,
        }
        for h in rows
    ]


@app.patch("/api/opportunities/{opp_id}", response_model=OpportunityOut, dependencies=[Depends(require_api_auth)])
def update_opportunity(opp_id: int, payload: OpportunityUpdate, db: Session = Depends(get_db)):
    opp = db.get(Opportunity, opp_id)
    if not opp:
        raise HTTPException(404, "Opportunity not found")
    old_status = opp.application_status
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(opp, k, v)
    if payload.application_status and payload.application_status != old_status:
        db.add(
            ApplicationHistory(
                opportunity_id=opp.id,
                event_type="status_changed",
                old_status=old_status,
                new_status=payload.application_status,
                actor="student",
                details=f"User changed status from {old_status} to {payload.application_status}.",
            )
        )
    db.commit()
    db.refresh(opp)
    sync_tracker_csv(db)
    return opp


@app.delete("/api/opportunities/{opp_id}", dependencies=[Depends(require_api_auth)])
def delete_opportunity(opp_id: int, db: Session = Depends(get_db)):
    opp = db.get(Opportunity, opp_id)
    if not opp:
        raise HTTPException(404, "Opportunity not found")
    db.delete(opp)
    db.commit()
    sync_tracker_csv(db)
    return {"deleted": True}


@app.get("/api/tracker/export.csv", dependencies=[Depends(require_api_auth)])
def export_tracker_csv(db: Session = Depends(get_db)):
    csv_path = Path(sync_tracker_csv(db))
    return Response(
        csv_path.read_text(encoding="utf-8"),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="placement_tracker.csv"'},
    )


@app.get("/api/reminders", dependencies=[Depends(require_api_auth)])
def reminders(db: Session = Depends(get_db)):
    rows = db.query(Reminder).join(Opportunity).order_by(Reminder.remind_on).all()
    return [
        {
            "id": r.id,
            "opportunity_id": r.opportunity_id,
            "company": r.opportunity.company,
            "role": r.opportunity.role,
            "remind_on": r.remind_on,
            "label": r.label,
            "completed": r.completed,
            "notified": r.notified,
            "retry_count": r.retry_count,
            "last_error": r.last_error,
            "deadline": r.opportunity.deadline,
        }
        for r in rows
    ]


@app.patch("/api/reminders/{reminder_id}", dependencies=[Depends(require_api_auth)])
def complete_reminder(reminder_id: int, db: Session = Depends(get_db)):
    r = db.get(Reminder, reminder_id)
    if not r:
        raise HTTPException(404, "Reminder not found")
    r.completed = True
    db.commit()
    return {"completed": True}


@app.get("/api/opportunities/{opp_id}/calendar", dependencies=[Depends(require_api_auth)])
def download_calendar(opp_id: int, db: Session = Depends(get_db)):
    opp = db.get(Opportunity, opp_id)
    if not opp:
        raise HTTPException(404, "Opportunity not found")
    try:
        content = calendar_ics(opp)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return Response(
        content,
        media_type="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="placement-{opp.id}.ics"'},
    )


@app.get("/api/calendar/feed.ics", dependencies=[Depends(require_api_auth)])
def calendar_feed(db: Session = Depends(get_db)):
    opps = db.query(Opportunity).order_by(Opportunity.deadline).all()
    content = build_calendar_feed(opps)
    return Response(
        content,
        media_type="text/calendar",
        headers={"Content-Disposition": 'attachment; filename="placementpilot-deadlines.ics"'},
    )


@app.get("/api/emails", dependencies=[Depends(require_api_auth)])
def list_emails(db: Session = Depends(get_db)):
    rows = db.query(EmailDraft).order_by(EmailDraft.created_at.desc()).all()
    return [
        {
            "id": e.id,
            "opportunity_id": e.opportunity_id,
            "company": e.opportunity.company,
            "role": e.opportunity.role,
            "recipient_email": e.recipient_email or e.opportunity.recruiter_email,
            "subject": e.subject,
            "body": e.body,
            "version": e.version,
            "content_hash": e.content_hash,
            "approved": e.approved,
            "delivery_status": e.delivery_status,
            "last_error": e.last_error,
            "artifact_path": e.artifact_path,
            "approved_at": e.approved_at,
            "sent_at": e.sent_at,
            "created_at": e.created_at,
            "approvals": [
                {
                    "id": a.id,
                    "draft_version": a.draft_version,
                    "decision": a.decision,
                    "decided_at": a.decided_at,
                    "invalidated_at": a.invalidated_at,
                }
                for a in e.approvals
            ],
        }
        for e in rows
    ]


@app.patch("/api/emails/{draft_id}", dependencies=[Depends(require_api_auth)])
def update_email(draft_id: int, payload: EmailUpdateIn, db: Session = Depends(get_db)):
    e = db.get(EmailDraft, draft_id)
    if not e:
        raise HTTPException(404, "Email draft not found")
    if e.delivery_status in ("SENT", "EXPORTED"):
        raise HTTPException(409, "Cannot edit an already dispatched/exported email.")
    if payload.recipient_email is not None:
        raw_recip = payload.recipient_email.strip()
        if raw_recip:
            valid_recip = validate_email_address(raw_recip)
            if not valid_recip:
                raise HTTPException(422, "Invalid recipient email address format.")
            e.recipient_email = valid_recip[:255]
        else:
            e.recipient_email = None
    if payload.subject is not None:
        e.subject = payload.subject[:255]
    if payload.body is not None:
        e.body = payload.body
    invalidate_draft_approvals(e, db)
    return {
        "saved": True,
        "id": e.id,
        "version": e.version,
        "delivery_status": e.delivery_status,
        "approved": e.approved,
    }


@app.post("/api/emails/{draft_id}/approve")
def approve_email_endpoint(draft_id: int, current_user=Depends(require_api_auth), db: Session = Depends(get_db)):
    draft = db.get(EmailDraft, draft_id)
    if not draft:
        raise HTTPException(404, "Email draft not found")
    actor = current_user.email if isinstance(current_user, User) else "student"
    try:
        approval = approve_email_draft(draft, db, decided_by=actor)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    return {
        "approved": True,
        "draft_id": draft.id,
        "version": draft.version,
        "delivery_status": draft.delivery_status,
        "approval_id": approval.id,
    }


@app.post("/api/emails/{draft_id}/send", dependencies=[Depends(require_api_auth)])
def dispatch_email_endpoint(draft_id: int, db: Session = Depends(get_db)):
    draft = db.get(EmailDraft, draft_id)
    if not draft:
        raise HTTPException(404, "Email draft not found")
    opp = db.get(Opportunity, draft.opportunity_id)
    if not opp:
        raise HTTPException(404, "Associated opportunity not found")
    try:
        result = dispatch_approved_email(draft, opp, db)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except RuntimeError as exc:
        raise HTTPException(502, str(exc))

    audit_run = WorkflowRun(
        source_name=f"Email dispatch: {opp.company}",
        trigger="human_approval",
        status="completed",
        observed_summary=f"Approved draft #{draft.id} v{draft.version} for {opp.company}.",
        understood_summary=f"Recipient={result['recipient']}, SMTP configured={bool(settings.smtp_host)}.",
        decision_summary=f"Dispatched with delivery_status={result['delivery_status']}.",
        plan=[{"step": 1, "tool": "send_external_email", "risk_tier": "EXTERNAL_REQUIRES_APPROVAL", "rationale": "Explicitly approved by student."}],
        tool_calls=[{"tool": "send_external_email", "risk_tier": "EXTERNAL_REQUIRES_APPROVAL", "status": "ok", "duration_ms": 0.0, "summary": f"Status={result['delivery_status']} -> {result['recipient']}"}],
        routing_decisions=[{"artifact": "Approved application email", "destination": result["artifact"] or f"SMTP ({result['recipient']})", "recipient": result["recipient"], "reason": "Verified draft approval."}],
        actions=[f"Email {result['delivery_status'].lower()} ({result['recipient']})."],
        metrics={"emails_dispatched": 1 if result["delivery_status"] == "SENT" else 0, "emails_exported": 1 if result["delivery_status"] == "EXPORTED" else 0},
        duration_seconds=0.01,
    )
    db.add(audit_run)
    db.commit()
    return {"approved": True, **result, "opportunity_status": opp.application_status}


@app.get("/api/emails/{draft_id}/eml", dependencies=[Depends(require_api_auth)])
def download_exported_eml(draft_id: int, db: Session = Depends(get_db)):
    draft = db.get(EmailDraft, draft_id)
    if not draft or not draft.artifact_path:
        raise HTTPException(404, "Exported EML artifact not found for this draft.")
    p = Path(draft.artifact_path)
    if not p.exists():
        raise HTTPException(404, "Exported EML file missing on disk.")
    return Response(
        p.read_bytes(),
        media_type="message/rfc822",
        headers={"Content-Disposition": f'attachment; filename="{p.name}"'},
    )


@app.get("/api/memory", response_model=list[MemoryRecordOut], dependencies=[Depends(require_api_auth)])
def list_memories(db: Session = Depends(get_db)):
    return (
        db.query(MemoryRecord)
        .filter(MemoryRecord.memory_type != "checkpoint")
        .order_by(MemoryRecord.updated_at.desc())
        .all()
    )


@app.post("/api/memory", response_model=MemoryRecordOut, dependencies=[Depends(require_api_auth)])
def create_memory(payload: MemoryRecordIn, db: Session = Depends(get_db)):
    rec = MemoryRecord(**payload.model_dump(), editable=True)
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec


@app.patch("/api/memory/{mem_id}", response_model=MemoryRecordOut, dependencies=[Depends(require_api_auth)])
def update_memory(mem_id: int, payload: MemoryRecordUpdateIn, db: Session = Depends(get_db)):
    rec = db.get(MemoryRecord, mem_id)
    if not rec:
        raise HTTPException(404, "Memory record not found")
    rec.value = payload.value
    if payload.relevance_tags is not None:
        rec.relevance_tags = [t.strip().lower() for t in payload.relevance_tags if t.strip()]
    db.commit()
    db.refresh(rec)
    return rec


@app.delete("/api/memory/{mem_id}", dependencies=[Depends(require_api_auth)])
def delete_memory(mem_id: int, db: Session = Depends(get_db)):
    rec = db.get(MemoryRecord, mem_id)
    if not rec:
        raise HTTPException(404, "Memory record not found")
    db.delete(rec)
    db.commit()
    return {"deleted": True}


@app.get("/api/history", dependencies=[Depends(require_api_auth)])
def history(db: Session = Depends(get_db)):
    rows = db.query(WorkflowRun).order_by(WorkflowRun.created_at.desc()).limit(50).all()
    return [
        {
            "id": r.id,
            "source_name": r.source_name,
            "trigger": r.trigger,
            "status": r.status,
            "observed_summary": r.observed_summary,
            "understood_summary": r.understood_summary,
            "decision_summary": r.decision_summary,
            "plan": r.plan or [],
            "tool_calls": r.tool_calls or [],
            "routing_decisions": r.routing_decisions or [],
            "safety_flags": r.safety_flags or [],
            "memory_notes": r.memory_notes or [],
            "actions": r.actions or [],
            "failures": r.failures or [],
            "metrics": r.metrics or {},
            "duration_seconds": r.duration_seconds,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@app.get("/api/dashboard", dependencies=[Depends(require_api_auth)])
def dashboard(db: Session = Depends(get_db)):
    opps = db.query(Opportunity).all()
    runs = db.query(WorkflowRun).all()
    drafts = db.query(EmailDraft).all()
    docs = db.query(SourceDocument).all()
    today = date.today()
    completed_runs = [r for r in runs if r.status == "completed"]
    failed_runs = [r for r in runs if r.status == "failed"]
    total_runtime = round(sum(r.duration_seconds or 0 for r in runs), 3)
    notice_runs = [r for r in completed_runs if r.trigger != "human_approval" and not (r.metrics or {}).get("duplicates_prevented")]
    baseline = get_manual_baseline(db)

    return {
        "total_opportunities": len(opps),
        "eligible_opportunities": sum(o.eligibility_status == "Eligible" for o in opps),
        "needs_verification": sum(o.eligibility_status == "Needs verification" for o in opps),
        "not_eligible": sum(o.eligibility_status == "Not eligible" for o in opps),
        "applications_submitted": sum(
            o.application_status in ("Applied", "Assessment Pending", "Interview", "Selected") for o in opps
        ),
        "pending_approvals": sum(d.delivery_status in ("DRAFT", "AWAITING_APPROVAL", "APPROVED") for d in drafts),
        "upcoming_deadlines": sum(
            o.deadline is not None and today <= o.deadline <= today + timedelta(days=7) for o in opps
        ),
        "next_deadlines": [
            {"id": o.id, "company": o.company, "role": o.role, "deadline": o.deadline}
            for o in sorted([o for o in opps if o.deadline and o.deadline >= today], key=lambda x: x.deadline)[:5]
        ],
        "recent_activity": min(5, len(runs)),
        "value_metrics": {
            "documents_received": len(docs),
            "total_runs": len(runs),
            "completed_runs": len(completed_runs),
            "failed_runs": len(failed_runs),
            "autonomous_runs": sum(r.trigger == "background_inbox" for r in runs),
            "duplicates_prevented": sum((r.metrics or {}).get("duplicates_prevented", 0) for r in runs),
            "files_moved": sum((r.metrics or {}).get("files_moved", 0) for r in runs),
            "calendar_events_created": sum((r.metrics or {}).get("calendar_created", 0) for r in runs),
            "reminders_scheduled": sum((r.metrics or {}).get("reminders_generated", 0) for r in runs),
            "emails_drafted": sum((r.metrics or {}).get("emails_drafted", 0) for r in runs),
            "emails_sent": sum(d.delivery_status == "SENT" for d in drafts),
            "emails_exported": sum(d.delivery_status == "EXPORTED" for d in drafts),
            "total_compute_seconds": total_runtime,
            "avg_processing_seconds": round(total_runtime / len(notice_runs), 3) if notice_runs else 0.0,
            "manual_baseline": baseline,
            "manual_reference_minutes": round(len(notice_runs) * baseline["total_minutes"], 2),
        },
    }


@app.get("/api/baseline", dependencies=[Depends(require_api_auth)])
def get_baseline(db: Session = Depends(get_db)):
    return get_manual_baseline(db)


@app.put("/api/baseline", dependencies=[Depends(require_api_auth)])
def update_baseline(payload: ManualBaselineIn, db: Session = Depends(get_db)):
    return save_manual_baseline(db, payload.model_dump())


@app.get("/api/autopilot/status", dependencies=[Depends(require_api_auth)])
def autopilot_status(db: Session = Depends(get_db)):
    dirs = ensure_data_dirs()
    pending = sorted(p.name for p in dirs["inbox"].iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS)
    archive_counts = {
        "eligible": len(list(dirs["archive_eligible"].iterdir())),
        "needs_verification": len(list(dirs["archive_needs_verification"].iterdir())),
        "not_eligible": len(list(dirs["archive_not_eligible"].iterdir())),
        "duplicates": len(list(dirs["archive_duplicates"].iterdir())),
        "failed": len(list(dirs["archive_failed"].iterdir())),
    }
    notifications = [
        {
            "id": n.id,
            "title": n.title,
            "message": n.message,
            "level": n.level,
            "channel": n.channel,
            "created_at": n.created_at,
        }
        for n in db.query(Notification).order_by(Notification.created_at.desc()).limit(15).all()
    ]
    return {
        "worker": worker_state,
        "inbox_dir": str(dirs["inbox"]),
        "pending_inbox_files": pending,
        "archive_counts": archive_counts,
        "tracker_csv_exists": (dirs["tracker"] / "placement_tracker.csv").exists(),
        "recent_notifications": notifications,
    }


@app.post("/api/autopilot/scan", dependencies=[Depends(require_api_auth)])
async def trigger_autopilot_scan(db: Session = Depends(get_db)):
    return await run_background_cycle(db=db)


@app.post("/api/autopilot/demo-batch", dependencies=[Depends(require_api_auth)])
async def load_and_run_demo_batch(db: Session = Depends(get_db)):
    """Stage 3 realistic notices (Eligible, Needs verification, Not eligible) in data/inbox and run autopilot."""
    dirs = ensure_data_dirs()
    sample_dir = Path(__file__).resolve().parent.parent / "sample_data"
    staged: list[str] = []
    for fname in ("sample_placement.txt", "sample_needs_verification.txt", "sample_not_eligible.txt"):
        src = sample_dir / fname
        if src.exists():
            dest = dirs["inbox"] / fname
            dest.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            staged.append(fname)
    result = await run_background_cycle(db=db)
    return {"staged_files": staged, **result}


@app.post("/api/benchmark/run", dependencies=[Depends(require_api_auth)])
async def run_benchmark_endpoint(db: Session = Depends(get_db)):
    return await run_ten_notice_benchmark(db=db)


@app.get("/api/benchmark/latest", dependencies=[Depends(require_api_auth)])
def get_latest_benchmark():
    dirs = ensure_data_dirs()
    p = dirs["reports"] / "benchmark_report.json"
    if not p.exists():
        return {"available": False}
    return {"available": True, **json.loads(p.read_text(encoding="utf-8"))}
