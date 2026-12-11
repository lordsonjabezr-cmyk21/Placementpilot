from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
import asyncio, time
from fastapi import FastAPI, Depends, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from .database import Base, engine, get_db, SessionLocal
from .models import StudentProfile, Opportunity, Reminder, EmailDraft, WorkflowRun
from .schemas import ProfileIn, OpportunityOut, OpportunityUpdate, ProcessTextIn
from .extraction import read_document, extract_job, ExtractionError
from .eligibility import evaluate
from .automation import create_reminders, draft_email, calendar_ics, STATUSES
from .config import settings

Base.metadata.create_all(bind=engine)

async def deadline_worker():
    while True:
        db = SessionLocal()
        try:
            today = date.today()
            for opp in db.query(Opportunity).all():
                if opp.deadline and opp.deadline < today and opp.application_status not in ("Applied", "Assessment Pending", "Interview", "Selected", "Rejected", "Deadline Missed"):
                    opp.application_status = "Deadline Missed"
            db.commit()
        finally: db.close()
        await asyncio.sleep(max(60, settings.reminder_check_seconds))

@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(deadline_worker())
    yield
    task.cancel()
    try: await task
    except asyncio.CancelledError: pass

app = FastAPI(title="PlacementPilot API", version="1.0.0", description="College placement workflow autopilot", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin, "http://localhost:5173", "http://127.0.0.1:5173"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

@app.get("/api/health")
def health(): return {"status":"ok", "llm_provider": settings.llm_provider if settings.llm_provider != "groq" or settings.groq_api_key else "rules (Groq key missing)"}

@app.get("/api/profile")
def get_profile(db: Session = Depends(get_db)):
    p = db.query(StudentProfile).first()
    return p or {"degree":"", "department":"", "graduation_year":None, "cgpa":None, "technical_skills":[], "preferred_roles":[], "preferred_locations":[]}

@app.put("/api/profile")
def save_profile(payload: ProfileIn, db: Session = Depends(get_db)):
    p = db.query(StudentProfile).first()
    if not p: p = StudentProfile(id=1); db.add(p)
    for k,v in payload.model_dump().items(): setattr(p,k,v)
    db.commit(); db.refresh(p); return p

async def process_notice(text: str, source_name: str, db: Session):
    started = time.perf_counter(); actions=[]; failures=[]
    job, provider = await extract_job(text)
    if not job.get("company") or not job.get("role"):
        raise HTTPException(422, detail={"message":"Could not confidently identify both company and role. Add those details to the notice and try again.", "extracted":job})
    profile = db.query(StudentProfile).first()
    eligibility, reasons = evaluate(job, profile)
    existing = db.query(Opportunity).filter(Opportunity.company.ilike(job["company"]), Opportunity.role.ilike(job["role"]), Opportunity.deadline == (date.fromisoformat(job["deadline"]) if job.get("deadline") else None)).first()
    if existing:
        opp=existing
        # Refresh extracted facts but retain student-maintained status and notes.
        for key, value in job.items():
            if value is not None and value != []: setattr(opp,key,value if key != "deadline" else date.fromisoformat(value))
        opp.eligibility_status=eligibility; opp.eligibility_reasons=reasons
        actions.append("Updated existing tracker record (duplicate prevented).")
    else:
        data = dict(job); data["deadline"] = date.fromisoformat(data["deadline"]) if data.get("deadline") else None
        opp=Opportunity(**data, eligibility_status=eligibility, eligibility_reasons=reasons, application_status="Eligible" if eligibility=="Eligible" else "New", source_name=source_name)
        db.add(opp); db.flush(); actions.append("Created application tracker record.")
    db.commit(); db.refresh(opp)
    if opp.deadline:
        offsets=tuple(int(x.strip()) for x in settings.reminder_days.split(",") if x.strip().isdigit() and int(x.strip()) > 0) or (7,3,1)
        count=create_reminders(db,opp,offsets=offsets); actions.append(f"Generated {count} new in-app reminder(s)." if count else "No new reminders needed.")
    else: actions.append("Reminder generation skipped: deadline not confirmed.")
    subject, body = draft_email(opp, profile)
    draft=EmailDraft(opportunity_id=opp.id, subject=subject, body=body)
    db.add(draft); db.commit(); db.refresh(draft); actions.append("Prepared application email draft (not sent; approval required).")
    elapsed=round(time.perf_counter()-started,3)
    run=WorkflowRun(source_name=source_name, status="completed", actions=actions, failures=failures, duration_seconds=elapsed,
        metrics={"opportunities_extracted":1,"eligible":int(eligibility=="Eligible"),"needs_verification":int(eligibility=="Needs verification"),"not_eligible":int(eligibility=="Not eligible"),"tracker_created":int("Created" in actions[0]),"tracker_updated":int("Updated" in actions[0]),"reminders_generated":count if opp.deadline else 0,"emails_drafted":1,"llm_provider":provider})
    db.add(run); db.commit(); db.refresh(run)
    return {"opportunity":OpportunityOut.model_validate(opp), "email_draft": {"id":draft.id,"subject":draft.subject,"body":draft.body}, "report":{"run_id":run.id,"status":run.status,"actions":actions,"failures":failures,"metrics":run.metrics,"processing_seconds":elapsed,"manual_time_estimate_minutes":8,"time_saved_estimate_minutes":max(0, round(8-elapsed/60,2)),"estimate_note":"8-minute manual baseline is an illustrative estimate, not a measured user benchmark."}}

@app.post("/api/process/text")
async def process_text(payload: ProcessTextIn, db: Session = Depends(get_db)):
    return await process_notice(payload.text, payload.source_name, db)

@app.post("/api/process/upload")
async def process_upload(file: UploadFile = File(...), db: Session = Depends(get_db)):
    content=await file.read()
    if len(content)>10*1024*1024: raise HTTPException(413,"File exceeds 10 MB limit.")
    try: text=read_document(file.filename or "upload.txt",content)
    except Exception as e: raise HTTPException(400,str(e))
    if len(text.strip())<20: raise HTTPException(422,"No readable placement text found in the document.")
    return await process_notice(text,file.filename or "Uploaded document",db)

@app.get("/api/opportunities", response_model=list[OpportunityOut])
def list_opportunities(q: str|None=None, status: str|None=None, db: Session=Depends(get_db)):
    query=db.query(Opportunity)
    if q: query=query.filter((Opportunity.company.ilike(f"%{q}%")) | (Opportunity.role.ilike(f"%{q}%")))
    if status: query=query.filter(Opportunity.application_status==status)
    return query.order_by(Opportunity.created_at.desc()).all()

@app.patch("/api/opportunities/{opp_id}", response_model=OpportunityOut)
def update_opportunity(opp_id:int, payload:OpportunityUpdate, db:Session=Depends(get_db)):
    opp=db.get(Opportunity,opp_id)
    if not opp: raise HTTPException(404,"Opportunity not found")
    for k,v in payload.model_dump(exclude_unset=True).items(): setattr(opp,k,v)
    db.commit(); db.refresh(opp); return opp

@app.delete("/api/opportunities/{opp_id}")
def delete_opportunity(opp_id:int,db:Session=Depends(get_db)):
    opp=db.get(Opportunity,opp_id)
    if not opp: raise HTTPException(404,"Opportunity not found")
    db.delete(opp); db.commit(); return {"deleted":True}

@app.get("/api/reminders")
def reminders(db:Session=Depends(get_db)):
    rows=db.query(Reminder).join(Opportunity).order_by(Reminder.remind_on).all()
    return [{"id":r.id,"opportunity_id":r.opportunity_id,"company":r.opportunity.company,"role":r.opportunity.role,"remind_on":r.remind_on,"label":r.label,"completed":r.completed,"deadline":r.opportunity.deadline} for r in rows]

@app.patch("/api/reminders/{reminder_id}")
def complete_reminder(reminder_id:int, db:Session=Depends(get_db)):
    r=db.get(Reminder,reminder_id)
    if not r: raise HTTPException(404,"Reminder not found")
    r.completed=True; db.commit(); return {"completed":True}

@app.get("/api/opportunities/{opp_id}/calendar")
def download_calendar(opp_id:int,db:Session=Depends(get_db)):
    opp=db.get(Opportunity,opp_id)
    if not opp: raise HTTPException(404,"Opportunity not found")
    try: content=calendar_ics(opp)
    except ValueError as e: raise HTTPException(422,str(e))
    return Response(content,media_type="text/calendar",headers={"Content-Disposition":f'attachment; filename="placement-{opp.id}.ics"'})

@app.get("/api/emails")
def list_emails(db:Session=Depends(get_db)):
    rows=db.query(EmailDraft).order_by(EmailDraft.created_at.desc()).all()
    return [{"id":e.id,"opportunity_id":e.opportunity_id,"company":e.opportunity.company,"role":e.opportunity.role,"subject":e.subject,"body":e.body,"approved":e.approved,"created_at":e.created_at} for e in rows]

@app.patch("/api/emails/{draft_id}")
def update_email(draft_id:int, payload:dict, db:Session=Depends(get_db)):
    e=db.get(EmailDraft,draft_id)
    if not e: raise HTTPException(404,"Email draft not found")
    if "subject" in payload: e.subject=str(payload["subject"])[:255]
    if "body" in payload: e.body=str(payload["body"])
    db.commit(); return {"saved":True,"id":e.id}

@app.get("/api/history")
def history(db:Session=Depends(get_db)):
    rows=db.query(WorkflowRun).order_by(WorkflowRun.created_at.desc()).limit(50).all()
    return [{"id":r.id,"source_name":r.source_name,"status":r.status,"actions":r.actions,"failures":r.failures,"metrics":r.metrics,"duration_seconds":r.duration_seconds,"created_at":r.created_at} for r in rows]

@app.get("/api/dashboard")
def dashboard(db:Session=Depends(get_db)):
    opps=db.query(Opportunity).all(); today=date.today()
    return {"total_opportunities":len(opps),"eligible_opportunities":sum(o.eligibility_status=="Eligible" for o in opps),"needs_verification":sum(o.eligibility_status=="Needs verification" for o in opps),"applications_submitted":sum(o.application_status in ("Applied","Assessment Pending","Interview","Selected") for o in opps),"upcoming_deadlines":sum(o.deadline is not None and today<=o.deadline<=today+timedelta(days=7) for o in opps),"next_deadlines":[{"id":o.id,"company":o.company,"role":o.role,"deadline":o.deadline} for o in sorted([o for o in opps if o.deadline and o.deadline>=today],key=lambda x:x.deadline)[:5]],"recent_activity":db.query(WorkflowRun).order_by(WorkflowRun.created_at.desc()).limit(5).count()}
