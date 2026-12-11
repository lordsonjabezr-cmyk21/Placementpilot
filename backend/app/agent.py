"""Deterministic Workflow Coordinator + Plan-and-Execute Agent executing through the typed ToolRegistry."""
from datetime import date
import json
from pathlib import Path
import time
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .automation import (
    compute_draft_hash,
    create_reminders,
    create_verification_reminder,
    draft_email,
    move_inbox_file,
    record_notification,
    sync_tracker_csv,
    write_ics_file,
)
from .config import settings
from .eligibility import evaluate_with_memory
from .extraction import extract_job
from .memory import recall_student_context, record_outcome_memories
from .models import (
    ApplicationHistory,
    EmailDraft,
    Opportunity,
    SourceDocument,
    WorkflowRun,
    WorkflowStep,
)
from .schemas import ExecutionPlanSchema, PlanStepSchema
from .security import compute_sha256
from .tools import ToolPermissionError, ToolRegistry, build_default_registry


def _deterministic_plan(eligibility_status: str, has_deadline: bool, has_inbox_file: bool) -> list[dict[str, Any]]:
    steps = [
        {"step": 1, "tool": "upsert_opportunity_tracker", "args": {}, "risk_tier": "SAFE_LOCAL_WRITE", "rationale": "Persist or deduplicate canonical opportunity record."},
        {"step": 2, "tool": "sync_tracker_sheet", "args": {}, "risk_tier": "SAFE_LOCAL_WRITE", "rationale": "Regenerate placement_tracker.csv from canonical database."},
    ]
    step_no = 3
    if eligibility_status == "Eligible":
        if has_deadline:
            steps.append({"step": step_no, "tool": "create_calendar_event", "args": {}, "risk_tier": "SAFE_LOCAL_WRITE", "rationale": "Write .ics calendar file for confirmed deadline."}); step_no += 1
            steps.append({"step": step_no, "tool": "schedule_reminders", "args": {"mode": "deadline"}, "risk_tier": "SAFE_LOCAL_WRITE", "rationale": "Schedule persistent 7/3/1-day deadline reminders."}); step_no += 1
        steps.append({"step": step_no, "tool": "prepare_email_draft", "args": {"mode": "application"}, "risk_tier": "SAFE_LOCAL_WRITE", "rationale": "Prepare application email draft (AWAITING_APPROVAL)."}); step_no += 1
        steps.append({"step": step_no, "tool": "dispatch_student_notification", "args": {"priority": "high"}, "risk_tier": "SAFE_LOCAL_WRITE", "rationale": "Send high-priority notification to student."}); step_no += 1
        bucket = "eligible"
    elif eligibility_status == "Needs verification":
        if has_deadline:
            steps.append({"step": step_no, "tool": "create_calendar_event", "args": {}, "risk_tier": "SAFE_LOCAL_WRITE", "rationale": "Write tentative .ics deadline event pending verification."}); step_no += 1
        steps.append({"step": step_no, "tool": "schedule_reminders", "args": {"mode": "verification"}, "risk_tier": "SAFE_LOCAL_WRITE", "rationale": "Schedule verification reminder for missing criteria."}); step_no += 1
        steps.append({"step": step_no, "tool": "prepare_email_draft", "args": {"mode": "clarification"}, "risk_tier": "SAFE_LOCAL_WRITE", "rationale": "Prepare clarification inquiry draft (AWAITING_APPROVAL)."}); step_no += 1
        steps.append({"step": step_no, "tool": "dispatch_student_notification", "args": {"priority": "normal"}, "risk_tier": "SAFE_LOCAL_WRITE", "rationale": "Notify student of missing or ambiguous requirements."}); step_no += 1
        bucket = "needs_verification"
    else:
        steps.append({"step": step_no, "tool": "dispatch_student_notification", "args": {"priority": "low"}, "risk_tier": "SAFE_LOCAL_WRITE", "rationale": "Notify student of ineligible drive without calendar/email clutter."}); step_no += 1
        bucket = "not_eligible"

    if has_inbox_file:
        steps.append({"step": step_no, "tool": "route_and_move_file", "args": {"bucket": bucket}, "risk_tier": "SAFE_LOCAL_WRITE", "rationale": f"Archive inbox document into archive/{bucket}/."})
    return steps


async def _llm_plan_if_enabled(
    job: dict,
    eval_result: dict,
    memory_ctx: dict,
    has_inbox_file: bool,
    safety_flags: list[str],
) -> tuple[list[dict[str, Any]], str]:
    provider = settings.llm_provider.lower()
    api_key = settings.active_api_key
    fallback = _deterministic_plan(eval_result["eligibility_status"], bool(job.get("deadline")), has_inbox_file)
    if provider not in ("groq", "openai", "openai_compatible") or not api_key:
        return fallback, "deterministic"

    registry = build_default_registry()
    try:
        import httpx

        context_payload = {
            "company": job.get("company"),
            "role": job.get("role"),
            "eligibility_status": eval_result["eligibility_status"],
            "match_score": eval_result["match_score"],
            "has_deadline": bool(job.get("deadline")),
            "recruiter_email": job.get("recruiter_email"),
            "has_inbox_file": has_inbox_file,
            "memory_notes": memory_ctx.get("memory_notes", []),
        }
        system_msg = (
            "You are the PlacementPilot Planning Agent. Select an ordered list of permitted tools from the registry "
            "to process this opportunity safely. Never include 'send_external_email' because external sending requires human approval. "
            "Return JSON: {\"goal\": \"Process placement notification\", \"steps\": [{\"tool\": str, \"args\": object, \"rationale\": str}]}."
        )
        base_url = settings.llm_base_url.rstrip("/")
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": settings.active_model,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system_msg},
                        {"role": "user", "content": json.dumps({"context": context_payload, "available_tools": registry.to_openai_tools(allow_external=False)})},
                    ],
                },
            )
            r.raise_for_status()
            parsed = r.json()["choices"][0]["message"]["content"]
            obj = json.loads(parsed)
            raw_plan = obj.get("steps") or obj.get("plan") or []
        validated: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_plan, start=1):
            tname = str(item.get("tool", ""))
            spec = registry.get(tname)
            if not spec:
                safety_flags.append(f"Blocked unknown LLM-planned tool: {tname}")
                continue
            if spec.risk_tier == "EXTERNAL_REQUIRES_APPROVAL":
                safety_flags.append(f"Blocked autonomous external tool '{tname}' per approval policy.")
                continue
            step_obj = PlanStepSchema(
                step=idx,
                tool=tname,
                args=item.get("args") if isinstance(item.get("args"), dict) else {},
                risk_tier=spec.risk_tier,
                rationale=str(item.get("rationale") or spec.description)[:240],
            )
            validated.append(step_obj.model_dump())

        planned_names = {s["tool"] for s in validated}
        if not validated or "upsert_opportunity_tracker" not in planned_names or "sync_tracker_sheet" not in planned_names:
            return fallback, "deterministic"
        if has_inbox_file and "route_and_move_file" not in planned_names:
            bucket = eval_result["routed_bucket"]
            validated.append(
                {
                    "step": len(validated) + 1,
                    "tool": "route_and_move_file",
                    "args": {"bucket": bucket},
                    "risk_tier": "SAFE_LOCAL_WRITE",
                    "rationale": f"Ensure ingested inbox file is moved to archive/{bucket}/.",
                }
            )
        plan_schema = ExecutionPlanSchema(goal="Process placement notification", planner_mode=f"llm:{provider}", steps=[PlanStepSchema(**s) for s in validated])
        return [s.model_dump() for s in plan_schema.steps], plan_schema.planner_mode
    except Exception as exc:
        safety_flags.append(f"LLM planner fallback ({type(exc).__name__}); executed deterministic plan.")
        return fallback, "deterministic"


async def run_autopilot_workflow(
    text: str,
    source_name: str,
    db: Session,
    trigger: str = "manual_text",
    inbox_file_path: Path | None = None,
    data_dir: Path | None = None,
    mime_type: str = "text/plain",
    file_size: int | None = None,
    raw_bytes: bytes | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    actions: list[str] = []
    failures: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    routing_decisions: list[dict[str, str]] = []

    content_hash = compute_sha256(raw_bytes if raw_bytes is not None else text)
    existing_doc = db.query(SourceDocument).filter(SourceDocument.content_hash == content_hash).first()

    # Background inbox skips exact SHA-256 duplicates to guarantee idempotency across restarts/copies.
    if trigger == "background_inbox" and existing_doc and existing_doc.status == "completed":
        archived_dup = None
        if inbox_file_path and inbox_file_path.exists():
            archived_dup = move_inbox_file(inbox_file_path, "duplicates", data_dir=data_dir)
        elapsed = round(time.perf_counter() - started, 3)
        dup_run = WorkflowRun(
            source_document_id=existing_doc.id,
            source_name=source_name,
            trigger=trigger,
            status="completed",
            observed_summary=f"Duplicate document SHA-256={content_hash[:12]} matching SourceDocument #{existing_doc.id}.",
            understood_summary="Identical document already processed previously.",
            decision_summary="Skipped duplicate processing and archived file.",
            actions=["Skipped duplicate inbox file (SHA-256 already processed)."],
            routing_decisions=[
                {
                    "artifact": "Duplicate inbox file",
                    "destination": f"data/archive/duplicates/{Path(archived_dup).name}" if archived_dup else "skipped",
                    "recipient": "duplicates archive",
                    "reason": "Idempotent SHA-256 hash match",
                }
            ],
            metrics={"opportunities_extracted": 0, "duplicates_prevented": 1, "files_moved": int(bool(archived_dup))},
            duration_seconds=elapsed,
        )
        db.add(dup_run)
        db.commit()
        db.refresh(dup_run)
        return {"duplicate_skipped": True, "run": dup_run, "elapsed": elapsed}

    if existing_doc:
        source_doc = existing_doc
        source_doc.status = "processing"
        db.commit()
    else:
        source_doc = SourceDocument(
            content_hash=content_hash,
            filename=source_name[:255],
            mime_type=mime_type[:100],
            file_size=file_size if file_size is not None else len(text.encode("utf-8")),
            source_channel="inbox" if trigger == "background_inbox" else "manual",
            raw_text=text[:20000],
            status="processing",
        )
        db.add(source_doc)
        db.commit()
        db.refresh(source_doc)

    # OBSERVE & UNDERSTAND (extraction + safety scan)
    t_ext = time.perf_counter()
    job, provider, safety_flags = await extract_job(text)
    extract_ms = round((time.perf_counter() - t_ext) * 1000, 2)
    tool_calls.append(
        {
            "tool": "extract_job_details",
            "risk_tier": "READ_ONLY",
            "status": "ok" if job.get("company") and job.get("role") else "incomplete",
            "duration_ms": extract_ms,
            "summary": f"Provider={provider}; company={job.get('company')}; role={job.get('role')}",
        }
    )

    if not job.get("company") or not job.get("role"):
        failures.append("Could not confidently identify both company and role.")
        archived_fail = None
        if inbox_file_path and inbox_file_path.exists():
            archived_fail = move_inbox_file(inbox_file_path, "failed", data_dir=data_dir)
            actions.append(f"Moved unparseable file to failed archive: {Path(archived_fail).name}")
        source_doc.status = "failed"
        source_doc.error_message = failures[0]
        source_doc.archived_path = archived_fail
        elapsed = round(time.perf_counter() - started, 3)
        run = WorkflowRun(
            source_document_id=source_doc.id,
            source_name=source_name,
            trigger=trigger,
            status="failed",
            observed_summary=f"Received {source_name} ({len(text)} chars, sha256={content_hash[:12]}).",
            understood_summary="Extraction could not identify both company and role.",
            decision_summary="Rejected incomplete notice and quarantined file if from inbox.",
            tool_calls=tool_calls,
            safety_flags=safety_flags,
            actions=actions,
            failures=failures,
            duration_seconds=elapsed,
            metrics={"opportunities_extracted": 0, "llm_provider": provider, "archived_failed": archived_fail},
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return {"error": "missing_company_or_role", "extracted": job, "run_id": run.id}

    # REMEMBER & EVALUATE
    t_mem = time.perf_counter()
    memory_ctx = recall_student_context(
        db=db,
        company=job.get("company"),
        role=job.get("role"),
        required_skills=job.get("required_skills"),
        location=job.get("location"),
    )
    mem_ms = round((time.perf_counter() - t_mem) * 1000, 2)
    tool_calls.append(
        {
            "tool": "lookup_student_memory",
            "risk_tier": "READ_ONLY",
            "status": "ok",
            "duration_ms": mem_ms,
            "summary": f"Prior company={memory_ctx['prior_company_count']}; skill_gaps={len(memory_ctx['skill_gaps'])}",
        }
    )

    t_eval = time.perf_counter()
    eval_result = evaluate_with_memory(job, memory_ctx["profile"], memory_ctx)
    eval_ms = round((time.perf_counter() - t_eval) * 1000, 2)
    eligibility = eval_result["eligibility_status"]
    reasons = eval_result["reasons"]
    bucket = eval_result["routed_bucket"]
    tool_calls.append(
        {
            "tool": "evaluate_eligibility",
            "risk_tier": "READ_ONLY",
            "status": "ok",
            "duration_ms": eval_ms,
            "summary": f"Decision={eval_result['decision']}; score={eval_result['match_score']}/100; completeness={eval_result['evidence_completeness']}",
        }
    )

    # PLAN
    plan, planner_mode = await _llm_plan_if_enabled(
        job=job,
        eval_result=eval_result,
        memory_ctx=memory_ctx,
        has_inbox_file=bool(inbox_file_path),
        safety_flags=safety_flags,
    )

    # Create WorkflowExecution + WorkflowSteps BEFORE tool execution so ToolExecution rows link cleanly
    run = WorkflowRun(
        source_document_id=source_doc.id,
        source_name=source_name,
        trigger=trigger,
        status="running",
        observed_summary=f"Observed {source_name} via {trigger} (sha256={content_hash[:12]}).",
        understood_summary=f"{job['company']} — {job['role']} (deadline={job.get('deadline') or 'unspecified'}, recruiter={job.get('recruiter_email') or 'unspecified'}).",
        decision_summary=f"Classified {eval_result['decision']} -> route '{bucket}' ({eval_result['explanation']})",
        plan=plan,
        safety_flags=safety_flags,
        memory_notes=list(memory_ctx.get("memory_notes", [])),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    step_rows: dict[int, WorkflowStep] = {}
    for s in plan:
        ws = WorkflowStep(
            execution_id=run.id,
            step_order=s["step"],
            tool_name=s["tool"],
            rationale=s["rationale"],
            risk_tier=s["risk_tier"],
            status="planned",
        )
        db.add(ws)
        db.flush()
        step_rows[s["step"]] = ws
    db.commit()

    # Shared execution state for tool handlers
    exec_state: dict[str, Any] = {
        "opp": None,
        "tracker_created": 0,
        "tracker_updated": 0,
        "duplicates_prevented": 0,
        "calendar_filename": None,
        "reminders_generated": 0,
        "draft": None,
        "archived_path": None,
        "notifications_sent": 0,
    }

    def h_upsert(inp, ctx):
        deadline_date = date.fromisoformat(job["deadline"]) if job.get("deadline") else None
        existing = (
            db.query(Opportunity)
            .filter(
                Opportunity.company.ilike(job["company"]),
                Opportunity.role.ilike(job["role"]),
                Opportunity.deadline == deadline_date,
            )
            .first()
        )
        if existing:
            opp = existing
            old_status = opp.application_status
            for key, value in job.items():
                if value is not None and value != []:
                    setattr(opp, key, value if key != "deadline" else deadline_date)
            opp.source_document_id = source_doc.id
            opp.eligibility_status = eligibility
            opp.eligibility_reasons = reasons
            opp.matched_criteria = eval_result["matched_criteria"]
            opp.failed_criteria = eval_result["failed_criteria"]
            opp.missing_criteria = eval_result["missing_criteria"]
            opp.evidence_completeness = eval_result["evidence_completeness"]
            opp.source_references = eval_result["source_references"]
            opp.match_score = eval_result["match_score"]
            opp.skill_gaps = eval_result["skill_gaps"]
            opp.routed_bucket = bucket
            exec_state["tracker_updated"] = 1
            exec_state["duplicates_prevented"] = 1
            db.add(
                ApplicationHistory(
                    opportunity_id=opp.id,
                    event_type="dedup_updated",
                    old_status=old_status,
                    new_status=opp.application_status,
                    actor="autopilot",
                    details=f"Updated existing record from {source_name} (duplicate prevented).",
                )
            )
            actions.append("Updated existing tracker record (duplicate prevented).")
            summary = f"Updated Opportunity #{opp.id} (duplicate prevented)"
        else:
            data = dict(job)
            data["deadline"] = deadline_date
            init_status = "Eligible" if eligibility == "Eligible" else "New"
            opp = Opportunity(
                **data,
                source_document_id=source_doc.id,
                eligibility_status=eligibility,
                eligibility_reasons=reasons,
                matched_criteria=eval_result["matched_criteria"],
                failed_criteria=eval_result["failed_criteria"],
                missing_criteria=eval_result["missing_criteria"],
                evidence_completeness=eval_result["evidence_completeness"],
                match_score=eval_result["match_score"],
                skill_gaps=eval_result["skill_gaps"],
                routed_bucket=bucket,
                application_status=init_status,
                source_name=source_name,
            )
            db.add(opp)
            try:
                db.flush()
                exec_state["tracker_created"] = 1
                db.add(
                    ApplicationHistory(
                        opportunity_id=opp.id,
                        event_type="created",
                        old_status=None,
                        new_status=init_status,
                        actor="autopilot",
                        details=f"Created from {source_name} ({eval_result['decision']}).",
                    )
                )
                actions.append("Created application tracker record.")
                summary = f"Created Opportunity #{opp.id}"
            except IntegrityError:
                db.rollback()
                opp = (
                    db.query(Opportunity)
                    .filter(
                        Opportunity.company.ilike(job["company"]),
                        Opportunity.role.ilike(job["role"]),
                        Opportunity.deadline == deadline_date,
                    )
                    .first()
                )
                exec_state["tracker_updated"] = 1
                exec_state["duplicates_prevented"] = 1
                actions.append("Updated existing tracker record (concurrent duplicate prevented).")
                summary = f"Updated Opportunity #{opp.id} (concurrent dedup)"
        db.commit()
        db.refresh(opp)
        exec_state["opp"] = opp
        routing_decisions.append(
            {
                "artifact": "Tracker record",
                "destination": f"SQLite Opportunity #{opp.id} ({bucket})",
                "recipient": "Student workspace",
                "reason": f"Decision={eval_result['decision']}, Match={eval_result['match_score']}%",
            }
        )
        return {"status": "ok", "summary": summary, "data": {"opportunity_id": opp.id}}

    def h_sync_csv(inp, ctx):
        csv_path = sync_tracker_csv(db, data_dir=data_dir)
        actions.append("Synchronized placement_tracker.csv spreadsheet.")
        routing_decisions.append(
            {
                "artifact": "Spreadsheet row",
                "destination": "data/tracker/placement_tracker.csv",
                "recipient": "Student master tracker",
                "reason": "Derived CSV synced from canonical DB records.",
            }
        )
        return {"status": "ok", "summary": f"Synced {Path(csv_path).name}", "data": {"csv_path": csv_path}}

    def h_calendar(inp, ctx):
        opp = exec_state["opp"]
        if opp and opp.deadline and eligibility != "Not eligible":
            fname = write_ics_file(opp, data_dir=data_dir)
            opp.calendar_file = fname
            db.commit()
            exec_state["calendar_filename"] = fname
            actions.append(f"Created calendar event file ({fname}).")
            routing_decisions.append(
                {
                    "artifact": "Deadline event (.ics)",
                    "destination": f"data/calendar/{fname}",
                    "recipient": "Student calendar",
                    "reason": f"Confirmed deadline {opp.deadline.isoformat()}",
                }
            )
            return {"status": "ok", "summary": f"Wrote {fname}", "data": {"calendar_file": fname}}
        return {"status": "skipped", "summary": "Skipped (no deadline or not eligible)", "data": {}}

    def h_reminders(inp, ctx):
        opp = exec_state["opp"]
        if not opp:
            return {"status": "skipped", "summary": "No opportunity record", "data": {}}
        if inp.mode == "deadline" and opp.deadline and eligibility == "Eligible":
            offsets = tuple(int(x.strip()) for x in settings.reminder_days.split(",") if x.strip().isdigit() and int(x.strip()) > 0) or (7, 3, 1)
            cnt = create_reminders(db, opp, offsets=offsets)
            exec_state["reminders_generated"] = cnt
            actions.append(f"Scheduled {cnt} deadline reminder(s)." if cnt else "Deadline reminders already up to date.")
            return {"status": "ok", "summary": f"Scheduled {cnt} deadline reminder(s)", "data": {"count": cnt}}
        if inp.mode == "verification" and eligibility == "Needs verification":
            cnt = create_verification_reminder(db, opp)
            exec_state["reminders_generated"] = cnt
            actions.append("Scheduled verification reminder for missing criteria.")
            return {"status": "ok", "summary": f"Scheduled {cnt} verification reminder", "data": {"count": cnt}}
        return {"status": "skipped", "summary": "Skipped reminders per routing policy", "data": {"count": 0}}

    def h_draft_email(inp, ctx):
        opp = exec_state["opp"]
        if not opp or eligibility == "Not eligible" or inp.mode == "skip":
            return {"status": "skipped", "summary": "Skipped email draft for ineligible drive", "data": {}}
        subject, body = draft_email(opp, memory_ctx["profile"], eligibility_status=eligibility, reasons=reasons)
        recipient = opp.recruiter_email or None
        d_hash = compute_draft_hash(recipient, subject, body)
        draft = EmailDraft(
            opportunity_id=opp.id,
            recipient_email=recipient,
            subject=subject,
            body=body,
            version=1,
            content_hash=d_hash,
            approved=False,
            delivery_status="AWAITING_APPROVAL",
        )
        db.add(draft)
        db.commit()
        db.refresh(draft)
        exec_state["draft"] = draft
        actions.append("Prepared email draft (AWAITING_APPROVAL; never auto-sent).")
        routing_decisions.append(
            {
                "artifact": "Email draft (approval-gated)",
                "destination": f"Approval Center (Draft #{draft.id})",
                "recipient": recipient or "Recruiter / Placement Cell (add recipient before sending)",
                "reason": "Application email" if eligibility == "Eligible" else "Eligibility clarification inquiry",
            }
        )
        return {"status": "ok", "summary": f"Draft #{draft.id} AWAITING_APPROVAL", "data": {"draft_id": draft.id}}

    async def h_notify(inp, ctx):
        opp = exec_state["opp"]
        title = f"{opp.company} — {opp.role} ({eligibility})"
        msg = f"Match score: {eval_result['match_score']}/100. " + (f"Deadline: {opp.deadline.isoformat()}." if opp.deadline else "No deadline stated.")
        await record_notification(
            title=title,
            message=msg,
            level=inp.priority,
            recipient="student",
            opportunity_id=opp.id,
            db=db,
            data_dir=data_dir,
        )
        exec_state["notifications_sent"] += 1
        actions.append(f"Dispatched {inp.priority}-priority student notification.")
        routing_decisions.append(
            {
                "artifact": "Student alert",
                "destination": "DB Notification + data/notifications/outbox.jsonl",
                "recipient": "Student",
                "reason": f"Priority={inp.priority} based on {eligibility}",
            }
        )
        return {"status": "ok", "summary": f"Recorded {inp.priority} notification", "data": {}}

    def h_move_file(inp, ctx):
        opp = exec_state["opp"]
        if inbox_file_path and inbox_file_path.exists():
            archived = move_inbox_file(inbox_file_path, inp.bucket, data_dir=data_dir)
            exec_state["archived_path"] = archived
            if opp:
                opp.archived_file = archived
            source_doc.archived_path = archived
            db.commit()
            actions.append(f"Moved notice file to archive/{inp.bucket}/.")
            routing_decisions.append(
                {
                    "artifact": "Source notice file",
                    "destination": f"data/archive/{inp.bucket}/{Path(archived).name}",
                    "recipient": f"{inp.bucket} archive",
                    "reason": f"Classified as {eval_result['decision']}",
                }
            )
            return {"status": "ok", "summary": f"Moved to archive/{inp.bucket}/{Path(archived).name}", "data": {"archived_path": archived}}
        return {"status": "skipped", "summary": "No inbox file to move", "data": {}}

    registry = build_default_registry(
        {
            "upsert_opportunity_tracker": h_upsert,
            "sync_tracker_sheet": h_sync_csv,
            "create_calendar_event": h_calendar,
            "schedule_reminders": h_reminders,
            "prepare_email_draft": h_draft_email,
            "dispatch_student_notification": h_notify,
            "route_and_move_file": h_move_file,
        }
    )

    # EXECUTE PLAN THROUGH REGISTRY
    for step in plan:
        tname = step["tool"]
        ws = step_rows.get(step["step"])
        try:
            res = await registry.execute(
                tname,
                step.get("args", {}),
                db=db,
                execution_id=run.id,
                authorized_external=False,
            )
            if ws:
                ws.status = res["status"]
                db.commit()
            tool_calls.append(
                {
                    "tool": tname,
                    "risk_tier": res["risk_tier"],
                    "status": res["status"],
                    "duration_ms": res["duration_ms"],
                    "summary": res["summary"],
                }
            )
        except ToolPermissionError as exc:
            safety_flags.append(str(exc))
            if ws:
                ws.status = "blocked"
                db.commit()
            tool_calls.append(
                {
                    "tool": tname,
                    "risk_tier": step.get("risk_tier", "UNKNOWN"),
                    "status": "blocked",
                    "duration_ms": 0.0,
                    "summary": str(exc),
                }
            )
        except Exception as exc:
            failures.append(f"Tool '{tname}' failed: {exc}")
            if ws:
                ws.status = "failed"
                db.commit()
            tool_calls.append(
                {
                    "tool": tname,
                    "risk_tier": step.get("risk_tier", "UNKNOWN"),
                    "status": "failed",
                    "duration_ms": 0.0,
                    "summary": str(exc),
                }
            )

    opp: Opportunity = exec_state["opp"]
    if opp:
        record_outcome_memories(db, opp, eligibility, eval_result["skill_gaps"])

    source_doc.status = "completed"
    elapsed = round(time.perf_counter() - started, 3)

    run.status = "completed" if exec_state["opp"] else "failed"
    run.tool_calls = tool_calls
    run.routing_decisions = routing_decisions
    run.safety_flags = safety_flags
    run.actions = actions
    run.failures = failures
    run.duration_seconds = elapsed
    run.metrics = {
        "opportunities_extracted": 1,
        "eligible": int(eligibility == "Eligible"),
        "needs_verification": int(eligibility == "Needs verification"),
        "not_eligible": int(eligibility == "Not eligible"),
        "tracker_created": exec_state["tracker_created"],
        "tracker_updated": exec_state["tracker_updated"],
        "duplicates_prevented": exec_state["duplicates_prevented"],
        "sheet_synced": 1,
        "calendar_created": int(bool(exec_state["calendar_filename"])),
        "reminders_generated": exec_state["reminders_generated"],
        "emails_drafted": int(bool(exec_state["draft"])),
        "files_moved": int(bool(exec_state["archived_path"])),
        "notifications_sent": exec_state["notifications_sent"],
        "llm_provider": provider,
        "planner_mode": planner_mode,
        "match_score": eval_result["match_score"],
        "evidence_completeness": eval_result["evidence_completeness"],
    }
    db.commit()
    db.refresh(run)
    if opp:
        db.refresh(opp)

    return {
        "run": run,
        "opportunity": opp,
        "email_draft": exec_state["draft"],
        "elapsed": elapsed,
    }
