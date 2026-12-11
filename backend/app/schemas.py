from datetime import date, datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

Status = Literal[
    "New",
    "Eligible",
    "Applied",
    "Assessment Pending",
    "Interview",
    "Selected",
    "Rejected",
    "Deadline Missed",
]


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    role: str
    created_at: datetime


class AuthResponse(BaseModel):
    token: str
    expires_at: datetime
    user: UserOut


class ProfileIn(BaseModel):
    degree: str = ""
    department: str = ""
    graduation_year: int | None = None
    cgpa: float | None = Field(default=None, ge=0, le=10)
    active_backlogs: int = Field(default=0, ge=0, le=50)
    technical_skills: list[str] = []
    preferred_roles: list[str] = []
    preferred_locations: list[str] = []


class ExtractedJobSchema(BaseModel):
    company: str | None = None
    role: str | None = None
    job_description: str | None = None
    required_skills: list[str] = []
    degree_requirement: str | None = None
    department_requirement: str | None = None
    graduation_batch: int | None = None
    minimum_cgpa: float | None = Field(default=None, ge=0, le=10)
    backlog_restriction: int | None = Field(default=None, ge=0, le=50)
    salary: str | None = None
    location: str | None = None
    deadline: str | None = None
    application_url: str | None = None
    recruiter_email: str | None = None
    required_documents: list[str] = []
    contradictions: list[str] = []
    source_references: list[str] = []


class EligibilityAnalysisSchema(BaseModel):
    decision: Literal["ELIGIBLE", "NOT_ELIGIBLE", "NEEDS_VERIFICATION"]
    eligibility_status: Literal["Eligible", "Not eligible", "Needs verification"]
    explanation: str
    reasons: list[str]
    matched_criteria: list[str]
    failed_criteria: list[str]
    missing_criteria: list[str]
    skill_gaps: list[str]
    evidence_completeness: float
    source_references: list[str]
    match_score: int
    routed_bucket: Literal["eligible", "needs_verification", "not_eligible"]


class PlanStepSchema(BaseModel):
    step: int
    tool: str
    args: dict[str, Any] = {}
    risk_tier: str
    rationale: str


class ExecutionPlanSchema(BaseModel):
    goal: str = "Process placement notification"
    planner_mode: str = "deterministic"
    steps: list[PlanStepSchema]


class OpportunityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    source_document_id: int | None = None
    company: str
    role: str
    job_description: str | None
    required_skills: list[str]
    degree_requirement: str | None
    department_requirement: str | None
    graduation_batch: int | None
    minimum_cgpa: float | None
    backlog_restriction: int | None = None
    salary: str | None
    location: str | None
    deadline: date | None
    application_url: str | None
    recruiter_email: str | None = None
    required_documents: list[str]
    eligibility_status: str
    eligibility_reasons: list[str]
    matched_criteria: list[str] = []
    failed_criteria: list[str] = []
    missing_criteria: list[str] = []
    evidence_completeness: float = 0.0
    source_references: list[str] = []
    contradictions: list[str] = []
    match_score: int = 0
    skill_gaps: list[str] = []
    routed_bucket: str = "needs_verification"
    calendar_file: str | None = None
    archived_file: str | None = None
    application_status: str
    notes: str
    source_name: str | None
    created_at: datetime
    updated_at: datetime | None = None


class OpportunityUpdate(BaseModel):
    application_status: Status | None = None
    notes: str | None = None


class ProcessTextIn(BaseModel):
    text: str = Field(min_length=20, max_length=100000)
    source_name: str = "Pasted text"


class EmailUpdateIn(BaseModel):
    recipient_email: str | None = None
    subject: str | None = None
    body: str | None = None


class EmailOut(BaseModel):
    id: int
    opportunity_id: int
    recipient_email: str | None = None
    subject: str
    body: str
    version: int = 1
    content_hash: str = ""
    approved: bool
    delivery_status: str = "AWAITING_APPROVAL"
    last_error: str | None = None
    artifact_path: str | None = None
    approved_at: datetime | None = None
    sent_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)


class MemoryRecordIn(BaseModel):
    memory_type: Literal["preference", "company_history", "skill_insight", "user_decision", "checkpoint"] = "user_decision"
    key: str = Field(min_length=1, max_length=200)
    value: str = Field(min_length=1, max_length=2000)
    provenance: str = "user"
    relevance_tags: list[str] = []


class MemoryRecordUpdateIn(BaseModel):
    value: str = Field(min_length=1, max_length=2000)
    relevance_tags: list[str] | None = None


class MemoryRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    memory_type: str
    key: str
    value: str
    provenance: str
    relevance_tags: list[str]
    editable: bool
    created_at: datetime
    updated_at: datetime


class ManualBaselineIn(BaseModel):
    read_minutes: float = Field(ge=0.1, le=60, default=2.0)
    extract_minutes: float = Field(ge=0.1, le=60, default=1.5)
    eligibility_minutes: float = Field(ge=0.1, le=60, default=1.5)
    tracker_minutes: float = Field(ge=0.1, le=60, default=1.0)
    reminder_minutes: float = Field(ge=0.1, le=60, default=1.0)
    email_minutes: float = Field(ge=0.1, le=60, default=1.0)
