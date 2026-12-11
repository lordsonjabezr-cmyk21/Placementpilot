from datetime import date, datetime, timezone
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(40), default="student")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    sessions: Mapped[list["UserSession"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class UserSession(Base):
    __tablename__ = "user_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    user: Mapped[User] = relationship(back_populates="sessions")


class StudentProfile(Base):
    __tablename__ = "student_profiles"
    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    degree: Mapped[str] = mapped_column(String(100), default="")
    department: Mapped[str] = mapped_column(String(120), default="")
    graduation_year: Mapped[int | None] = mapped_column(nullable=True)
    cgpa: Mapped[float | None] = mapped_column(Float, nullable=True)
    active_backlogs: Mapped[int] = mapped_column(Integer, default=0)
    technical_skills: Mapped[list] = mapped_column(JSON, default=list)
    preferred_roles: Mapped[list] = mapped_column(JSON, default=list)
    preferred_locations: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class SourceDocument(Base):
    __tablename__ = "source_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(100), default="text/plain")
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    source_channel: Mapped[str] = mapped_column(String(40), default="manual")  # manual | inbox | imap | benchmark
    raw_text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(40), default="pending", index=True)  # pending|processing|completed|failed|duplicate_skipped
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Opportunity(Base):
    __tablename__ = "opportunities"
    __table_args__ = (UniqueConstraint("company", "role", "deadline", name="uq_opportunity_identity"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("source_documents.id"), nullable=True)
    company: Mapped[str] = mapped_column(String(200), index=True)
    role: Mapped[str] = mapped_column(String(200), index=True)
    job_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    required_skills: Mapped[list] = mapped_column(JSON, default=list)
    degree_requirement: Mapped[str | None] = mapped_column(String(200), nullable=True)
    department_requirement: Mapped[str | None] = mapped_column(String(200), nullable=True)
    graduation_batch: Mapped[int | None] = mapped_column(nullable=True)
    minimum_cgpa: Mapped[float | None] = mapped_column(Float, nullable=True)
    backlog_restriction: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary: Mapped[str | None] = mapped_column(String(100), nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    application_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    recruiter_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    required_documents: Mapped[list] = mapped_column(JSON, default=list)
    eligibility_status: Mapped[str] = mapped_column(String(40), default="Needs verification", index=True)
    eligibility_reasons: Mapped[list] = mapped_column(JSON, default=list)
    matched_criteria: Mapped[list] = mapped_column(JSON, default=list)
    failed_criteria: Mapped[list] = mapped_column(JSON, default=list)
    missing_criteria: Mapped[list] = mapped_column(JSON, default=list)
    evidence_completeness: Mapped[float] = mapped_column(Float, default=0.0)
    source_references: Mapped[list] = mapped_column(JSON, default=list)
    contradictions: Mapped[list] = mapped_column(JSON, default=list)
    match_score: Mapped[int] = mapped_column(Integer, default=0)
    skill_gaps: Mapped[list] = mapped_column(JSON, default=list)
    routed_bucket: Mapped[str] = mapped_column(String(40), default="needs_verification")
    calendar_file: Mapped[str | None] = mapped_column(String(255), nullable=True)
    archived_file: Mapped[str | None] = mapped_column(String(500), nullable=True)
    application_status: Mapped[str] = mapped_column(String(40), default="New", index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    source_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    reminders: Mapped[list["Reminder"]] = relationship(back_populates="opportunity", cascade="all, delete-orphan")
    email_drafts: Mapped[list["EmailDraft"]] = relationship(back_populates="opportunity", cascade="all, delete-orphan")
    history_events: Mapped[list["ApplicationHistory"]] = relationship(back_populates="opportunity", cascade="all, delete-orphan")


class Reminder(Base):
    __tablename__ = "reminders"
    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id"), index=True)
    remind_on: Mapped[date] = mapped_column(Date, index=True)
    label: Mapped[str] = mapped_column(String(200))
    completed: Mapped[bool] = mapped_column(Boolean, default=False)
    notified: Mapped[bool] = mapped_column(Boolean, default=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    opportunity: Mapped[Opportunity] = relationship(back_populates="reminders")


class EmailDraft(Base):
    __tablename__ = "email_drafts"
    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id"), index=True)
    recipient_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    subject: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    delivery_status: Mapped[str] = mapped_column(String(40), default="AWAITING_APPROVAL", index=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    artifact_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    opportunity: Mapped[Opportunity] = relationship(back_populates="email_drafts")
    approvals: Mapped[list["Approval"]] = relationship(back_populates="draft", cascade="all, delete-orphan")


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("email_drafts.id"), index=True)
    draft_version: Mapped[int] = mapped_column(Integer)
    draft_hash: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(30), default="APPROVED")  # APPROVED | REVOKED
    decided_by: Mapped[str] = mapped_column(String(100), default="student")
    reason: Mapped[str] = mapped_column(String(255), default="Explicit student authorization")
    decided_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    draft: Mapped[EmailDraft] = relationship(back_populates="approvals")


class WorkflowRun(Base):
    __tablename__ = "workflow_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("source_documents.id"), nullable=True)
    source_name: Mapped[str] = mapped_column(String(255), default="Pasted text")
    trigger: Mapped[str] = mapped_column(String(40), default="manual_text", index=True)
    status: Mapped[str] = mapped_column(String(40), default="completed", index=True)
    observed_summary: Mapped[str] = mapped_column(Text, default="")
    understood_summary: Mapped[str] = mapped_column(Text, default="")
    decision_summary: Mapped[str] = mapped_column(Text, default="")
    plan: Mapped[list] = mapped_column(JSON, default=list)
    tool_calls: Mapped[list] = mapped_column(JSON, default=list)
    routing_decisions: Mapped[list] = mapped_column(JSON, default=list)
    safety_flags: Mapped[list] = mapped_column(JSON, default=list)
    memory_notes: Mapped[list] = mapped_column(JSON, default=list)
    actions: Mapped[list] = mapped_column(JSON, default=list)
    failures: Mapped[list] = mapped_column(JSON, default=list)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    steps: Mapped[list["WorkflowStep"]] = relationship(back_populates="execution", cascade="all, delete-orphan")
    tool_executions: Mapped[list["ToolExecution"]] = relationship(back_populates="execution", cascade="all, delete-orphan")


WorkflowExecution = WorkflowRun


class WorkflowStep(Base):
    __tablename__ = "workflow_steps"
    id: Mapped[int] = mapped_column(primary_key=True)
    execution_id: Mapped[int] = mapped_column(ForeignKey("workflow_runs.id"), index=True)
    step_order: Mapped[int] = mapped_column(Integer)
    tool_name: Mapped[str] = mapped_column(String(100))
    rationale: Mapped[str] = mapped_column(String(500), default="")
    risk_tier: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30), default="planned")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    execution: Mapped[WorkflowRun] = relationship(back_populates="steps")


class ToolExecution(Base):
    __tablename__ = "tool_executions"
    id: Mapped[int] = mapped_column(primary_key=True)
    execution_id: Mapped[int] = mapped_column(ForeignKey("workflow_runs.id"), index=True)
    tool_name: Mapped[str] = mapped_column(String(100), index=True)
    risk_tier: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30))  # ok | skipped | blocked | failed
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    input_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    output_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    execution: Mapped[WorkflowRun] = relationship(back_populates="tool_executions")


class MemoryRecord(Base):
    __tablename__ = "memory_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    memory_type: Mapped[str] = mapped_column(String(40), index=True)  # preference | company_history | skill_insight | user_decision | checkpoint
    key: Mapped[str] = mapped_column(String(200), index=True)
    value: Mapped[str] = mapped_column(Text)
    provenance: Mapped[str] = mapped_column(String(255), default="system")
    relevance_tags: Mapped[list] = mapped_column(JSON, default=list)
    editable: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_id: Mapped[int | None] = mapped_column(ForeignKey("opportunities.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(255))
    message: Mapped[str] = mapped_column(Text)
    level: Mapped[str] = mapped_column(String(20), default="info")
    recipient: Mapped[str] = mapped_column(String(100), default="student")
    channel: Mapped[str] = mapped_column(String(40), default="in_app")
    dispatched: Mapped[bool] = mapped_column(Boolean, default=True)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ApplicationHistory(Base):
    __tablename__ = "application_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(60))  # created|dedup_updated|status_changed|email_approved|email_exported|email_sent|deadline_missed
    old_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    new_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    actor: Mapped[str] = mapped_column(String(60), default="autopilot")
    details: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    opportunity: Mapped[Opportunity] = relationship(back_populates="history_events")
