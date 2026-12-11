"""Persistent Student Memory: profile, preferences, episodic history, and inspectable MemoryRecord store."""
import json
from sqlalchemy.orm import Session
from .models import MemoryRecord, Opportunity, StudentProfile


def upsert_memory_record(
    db: Session,
    memory_type: str,
    key: str,
    value: str,
    provenance: str = "system",
    relevance_tags: list[str] | None = None,
    editable: bool = True,
) -> MemoryRecord:
    existing = (
        db.query(MemoryRecord)
        .filter(MemoryRecord.memory_type == memory_type, MemoryRecord.key == key)
        .first()
    )
    tags = [t.strip().lower() for t in (relevance_tags or []) if t.strip()]
    if existing:
        existing.value = value
        existing.provenance = provenance
        if tags:
            existing.relevance_tags = sorted(set((existing.relevance_tags or []) + tags))
        db.commit()
        db.refresh(existing)
        return existing
    rec = MemoryRecord(
        memory_type=memory_type,
        key=key,
        value=value,
        provenance=provenance,
        relevance_tags=tags,
        editable=editable,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec


def sync_profile_memories(db: Session, profile: StudentProfile) -> None:
    if profile.preferred_roles:
        upsert_memory_record(
            db,
            memory_type="preference",
            key="preferred_roles",
            value=", ".join(profile.preferred_roles),
            provenance="student_profile",
            relevance_tags=[r.lower() for r in profile.preferred_roles],
        )
    if profile.preferred_locations:
        upsert_memory_record(
            db,
            memory_type="preference",
            key="preferred_locations",
            value=", ".join(profile.preferred_locations),
            provenance="student_profile",
            relevance_tags=[l.lower() for l in profile.preferred_locations],
        )


def retrieve_relevant_memories(db: Session, company: str | None, role: str | None, skills: list[str] | None) -> list[MemoryRecord]:
    tokens = set()
    if company:
        tokens.update(w.lower() for w in company.split() if len(w) > 2)
    if role:
        tokens.update(w.lower() for w in role.split() if len(w) > 2)
    for s in skills or []:
        tokens.add(s.strip().lower())

    rows = db.query(MemoryRecord).order_by(MemoryRecord.updated_at.desc()).limit(100).all()
    matched: list[MemoryRecord] = []
    for row in rows:
        if row.memory_type == "checkpoint":
            continue
        haystack = f"{row.key} {row.value} {' '.join(row.relevance_tags or [])}".lower()
        if any(tok in haystack for tok in tokens):
            matched.append(row)
    return matched[:10]


def recall_student_context(
    db: Session,
    company: str | None,
    role: str | None,
    required_skills: list[str] | None,
    location: str | None,
) -> dict:
    profile = db.query(StudentProfile).first()
    memory_notes: list[str] = []

    prior_company_opps: list[Opportunity] = []
    if company:
        prior_company_opps = (
            db.query(Opportunity)
            .filter(Opportunity.company.ilike(company.strip()))
            .order_by(Opportunity.created_at.desc())
            .all()
        )
    if prior_company_opps:
        summaries = [f"{o.role} ({o.application_status})" for o in prior_company_opps[:3]]
        memory_notes.append(f"Episodic memory: {len(prior_company_opps)} prior record(s) with {company}: {', '.join(summaries)}.")

    profile_skills = {s.strip().lower() for s in (profile.technical_skills or []) if s.strip()} if profile else set()
    req_skills = [s.strip() for s in (required_skills or []) if s.strip()]
    matching_skills = [s for s in req_skills if s.lower() in profile_skills]
    skill_gaps = [s for s in req_skills if s.lower() not in profile_skills]

    if req_skills:
        memory_notes.append(
            f"Skill memory: {len(matching_skills)}/{len(req_skills)} required skills matched"
            + (f"; missing: {', '.join(skill_gaps)}." if skill_gaps else ".")
        )

    role_match = False
    location_match = False
    if profile and role:
        pref_roles = [r.strip().lower() for r in (profile.preferred_roles or []) if r.strip()]
        if pref_roles and any(pr in role.lower() or role.lower() in pr for pr in pref_roles):
            role_match = True
            memory_notes.append(f"Preference match: role '{role}' aligns with your preferred roles.")
    if profile and location:
        pref_locs = [l.strip().lower() for l in (profile.preferred_locations or []) if l.strip()]
        if pref_locs and any(pl in location.lower() or location.lower() in pl for pl in pref_locs):
            location_match = True
            memory_notes.append(f"Preference match: location '{location}' aligns with your preferred locations.")

    stored_memories = retrieve_relevant_memories(db, company, role, required_skills)
    for rec in stored_memories:
        if rec.memory_type in ("user_decision", "company_history"):
            memory_notes.append(f"Stored memory [{rec.memory_type}] {rec.key}: {rec.value}")

    return {
        "profile": profile,
        "prior_company_count": len(prior_company_opps),
        "prior_statuses": [o.application_status for o in prior_company_opps],
        "matching_skills": matching_skills,
        "skill_gaps": skill_gaps,
        "role_match": role_match,
        "location_match": location_match,
        "stored_memories": [{"id": m.id, "type": m.memory_type, "key": m.key, "value": m.value, "provenance": m.provenance} for m in stored_memories],
        "memory_notes": memory_notes,
    }


def record_outcome_memories(db: Session, opp: Opportunity, eligibility_status: str, skill_gaps: list[str]) -> None:
    upsert_memory_record(
        db,
        memory_type="company_history",
        key=f"company:{opp.company.lower()}",
        value=f"Latest observed role '{opp.role}' ({eligibility_status}, status={opp.application_status})",
        provenance=f"opportunity:{opp.id}",
        relevance_tags=[opp.company.lower(), opp.role.lower()],
        editable=True,
    )
    if skill_gaps:
        upsert_memory_record(
            db,
            memory_type="skill_insight",
            key=f"skill_gaps:{opp.company.lower()}:{opp.role.lower()}",
            value=f"Missing skills for {opp.company} ({opp.role}): {', '.join(skill_gaps)}",
            provenance=f"opportunity:{opp.id}",
            relevance_tags=[s.lower() for s in skill_gaps] + [opp.company.lower()],
            editable=True,
        )


def get_manual_baseline(db: Session) -> dict[str, float]:
    rec = db.query(MemoryRecord).filter(MemoryRecord.memory_type == "checkpoint", MemoryRecord.key == "manual_baseline").first()
    defaults = {
        "read_minutes": 2.0,
        "extract_minutes": 1.5,
        "eligibility_minutes": 1.5,
        "tracker_minutes": 1.0,
        "reminder_minutes": 1.0,
        "email_minutes": 1.0,
    }
    if rec:
        try:
            loaded = json.loads(rec.value)
            defaults.update({k: float(v) for k, v in loaded.items() if k in defaults})
        except Exception:
            pass
    defaults["total_minutes"] = round(sum(defaults.values()), 2)
    return defaults


def save_manual_baseline(db: Session, baseline: dict[str, float]) -> dict[str, float]:
    clean = {k: float(v) for k, v in baseline.items() if k != "total_minutes"}
    upsert_memory_record(
        db,
        memory_type="checkpoint",
        key="manual_baseline",
        value=json.dumps(clean),
        provenance="user_baseline",
        relevance_tags=["benchmark"],
        editable=False,
    )
    clean["total_minutes"] = round(sum(clean.values()), 2)
    return clean
