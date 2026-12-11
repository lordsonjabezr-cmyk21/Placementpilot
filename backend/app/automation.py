from datetime import date, timedelta
from email.utils import formatdate
from .models import Opportunity, Reminder, EmailDraft, StudentProfile

STATUSES = ["New", "Eligible", "Applied", "Assessment Pending", "Interview", "Selected", "Rejected", "Deadline Missed"]

def create_reminders(db, opportunity: Opportunity, offsets=(7, 3, 1)) -> int:
    if not opportunity.deadline: return 0
    made = 0
    for days in offsets:
        remind_on = opportunity.deadline - timedelta(days=days)
        if remind_on < date.today(): continue
        exists = db.query(Reminder).filter_by(opportunity_id=opportunity.id, remind_on=remind_on).first()
        if not exists:
            db.add(Reminder(opportunity_id=opportunity.id, remind_on=remind_on, label=f"{opportunity.company}: deadline in {days} day(s)")); made += 1
    db.commit(); return made

def draft_email(opportunity: Opportunity, profile: StudentProfile | None) -> tuple[str, str]:
    student = "the applicant"
    if profile:
        student = profile.degree or "the applicant"
        if profile.department: student += f" ({profile.department})"
    subject = f"Application for {opportunity.role} – {opportunity.company}"
    skills = ", ".join((profile.technical_skills or [])[:5]) if profile else ""
    body = (f"Dear Hiring Team,\n\nI am writing to express my interest in the {opportunity.role} opportunity at {opportunity.company}. "
            f"I am pursuing {student}." + (f" My relevant technical skills include {skills}." if skills else "") +
            "\n\nI would appreciate the opportunity to discuss how my background aligns with the role. I have attached my resume for your consideration.\n\n"
            "Thank you for your time and consideration.\n\nRegards,\n[Your Name]\n[Phone Number] | [Email Address]")
    return subject, body

def calendar_ics(opportunity: Opportunity) -> str:
    deadline = opportunity.deadline
    if not deadline: raise ValueError("This opportunity has no confirmed deadline.")
    start = deadline.strftime("%Y%m%d")
    uid = f"placementpilot-{opportunity.id}@local"
    summary = f"Application deadline: {opportunity.company} – {opportunity.role}".replace(",", "\\,").replace(";", "\\;")
    description = (opportunity.application_url or "Review the placement opportunity").replace(",", "\\,").replace(";", "\\;")
    return "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//PlacementPilot//EN", "CALSCALE:GREGORIAN", "BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{__import__('datetime').datetime.now(__import__('datetime').timezone.utc).strftime('%Y%m%dT%H%M%SZ')}", f"DTSTART;VALUE=DATE:{start}", f"DTEND;VALUE=DATE:{(deadline + timedelta(days=1)).strftime('%Y%m%d')}", f"SUMMARY:{summary}", f"DESCRIPTION:{description}", "END:VEVENT", "END:VCALENDAR", ""])
