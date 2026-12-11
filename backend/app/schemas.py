from datetime import date, datetime
from pydantic import BaseModel, Field, ConfigDict, HttpUrl
from typing import Literal

Status = Literal["New", "Eligible", "Applied", "Assessment Pending", "Interview", "Selected", "Rejected", "Deadline Missed"]

class ProfileIn(BaseModel):
    degree: str = ""
    department: str = ""
    graduation_year: int | None = None
    cgpa: float | None = Field(default=None, ge=0, le=10)
    technical_skills: list[str] = []
    preferred_roles: list[str] = []
    preferred_locations: list[str] = []

class OpportunityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    company: str
    role: str
    job_description: str | None
    required_skills: list[str]
    degree_requirement: str | None
    department_requirement: str | None
    graduation_batch: int | None
    minimum_cgpa: float | None
    salary: str | None
    location: str | None
    deadline: date | None
    application_url: str | None
    required_documents: list[str]
    eligibility_status: str
    eligibility_reasons: list[str]
    application_status: str
    notes: str
    source_name: str | None
    created_at: datetime

class OpportunityUpdate(BaseModel):
    application_status: Status | None = None
    notes: str | None = None

class ProcessTextIn(BaseModel):
    text: str = Field(min_length=20, max_length=100000)
    source_name: str = "Pasted text"

class EmailOut(BaseModel):
    id: int
    opportunity_id: int
    subject: str
    body: str
    approved: bool
    model_config = ConfigDict(from_attributes=True)
