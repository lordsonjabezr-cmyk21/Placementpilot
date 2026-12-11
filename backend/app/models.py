from datetime import datetime, date, timezone
from sqlalchemy import String, Text, Date, DateTime, Float, JSON, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base

class StudentProfile(Base):
    __tablename__ = "student_profiles"
    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    degree: Mapped[str] = mapped_column(String(100), default="")
    department: Mapped[str] = mapped_column(String(120), default="")
    graduation_year: Mapped[int | None] = mapped_column(nullable=True)
    cgpa: Mapped[float | None] = mapped_column(Float, nullable=True)
    technical_skills: Mapped[list] = mapped_column(JSON, default=list)
    preferred_roles: Mapped[list] = mapped_column(JSON, default=list)
    preferred_locations: Mapped[list] = mapped_column(JSON, default=list)

class Opportunity(Base):
    __tablename__ = "opportunities"
    __table_args__ = (UniqueConstraint("company", "role", "deadline", name="uq_opportunity_identity"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company: Mapped[str] = mapped_column(String(200), index=True)
    role: Mapped[str] = mapped_column(String(200), index=True)
    job_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    required_skills: Mapped[list] = mapped_column(JSON, default=list)
    degree_requirement: Mapped[str | None] = mapped_column(String(200), nullable=True)
    department_requirement: Mapped[str | None] = mapped_column(String(200), nullable=True)
    graduation_batch: Mapped[int | None] = mapped_column(nullable=True)
    minimum_cgpa: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary: Mapped[str | None] = mapped_column(String(100), nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    application_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    required_documents: Mapped[list] = mapped_column(JSON, default=list)
    eligibility_status: Mapped[str] = mapped_column(String(40), default="Needs verification")
    eligibility_reasons: Mapped[list] = mapped_column(JSON, default=list)
    application_status: Mapped[str] = mapped_column(String(40), default="New")
    notes: Mapped[str] = mapped_column(Text, default="")
    source_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    reminders: Mapped[list["Reminder"]] = relationship(back_populates="opportunity", cascade="all, delete-orphan")
    email_drafts: Mapped[list["EmailDraft"]] = relationship(back_populates="opportunity", cascade="all, delete-orphan")

class Reminder(Base):
    __tablename__ = "reminders"
    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id"))
    remind_on: Mapped[date] = mapped_column(Date)
    label: Mapped[str] = mapped_column(String(200))
    completed: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    opportunity: Mapped[Opportunity] = relationship(back_populates="reminders")

class EmailDraft(Base):
    __tablename__ = "email_drafts"
    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id"))
    subject: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    approved: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    opportunity: Mapped[Opportunity] = relationship(back_populates="email_drafts")

class WorkflowRun(Base):
    __tablename__ = "workflow_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_name: Mapped[str] = mapped_column(String(255), default="Pasted text")
    status: Mapped[str] = mapped_column(String(40), default="completed")
    actions: Mapped[list] = mapped_column(JSON, default=list)
    failures: Mapped[list] = mapped_column(JSON, default=list)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
