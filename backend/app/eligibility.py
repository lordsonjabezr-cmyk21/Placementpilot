from .models import StudentProfile
from .schemas import EligibilityAnalysisSchema


def evaluate(job: dict, profile: StudentProfile | None) -> tuple[str, list[str]]:
    if not profile or not (profile.degree or profile.department or profile.graduation_year or profile.cgpa is not None):
        return "Needs verification", ["Complete your student profile before eligibility can be assessed."]
    failures, unknown = [], []
    if job.get("graduation_batch") is None:
        unknown.append("Graduation batch requirement is not stated.")
    elif profile.graduation_year is None:
        unknown.append("Your graduation year is missing from the profile.")
    elif job["graduation_batch"] != profile.graduation_year:
        failures.append(f"Required graduation batch: {job['graduation_batch']}; your batch: {profile.graduation_year}.")

    if job.get("minimum_cgpa") is None:
        unknown.append("Minimum CGPA requirement is not stated.")
    elif profile.cgpa is None:
        unknown.append("Your CGPA is missing from the profile.")
    elif profile.cgpa < job["minimum_cgpa"]:
        failures.append(f"Minimum CGPA is {job['minimum_cgpa']}; your CGPA is {profile.cgpa}.")

    degree = job.get("degree_requirement")
    if degree:
        if not profile.degree:
            unknown.append("Your degree is missing from the profile.")
        elif profile.degree.lower() not in degree.lower() and degree.lower() not in profile.degree.lower():
            failures.append(f"Degree requirement '{degree}' does not match your degree '{profile.degree}'.")
    else:
        unknown.append("Degree requirement is not stated.")

    dept = job.get("department_requirement")
    if dept:
        if not profile.department:
            unknown.append("Your department is missing from the profile.")
        elif profile.department.lower() not in dept.lower() and dept.lower() not in profile.department.lower():
            failures.append(f"Department requirement '{dept}' does not match your department '{profile.department}'.")

    backlog_limit = job.get("backlog_restriction")
    if backlog_limit is not None:
        student_backlogs = getattr(profile, "active_backlogs", 0) or 0
        if student_backlogs > backlog_limit:
            failures.append(f"Maximum allowed active backlogs: {backlog_limit}; your active backlogs: {student_backlogs}.")

    if job.get("contradictions"):
        unknown.extend(job["contradictions"])

    if failures:
        return "Not eligible", failures + unknown
    if unknown:
        return "Needs verification", unknown
    return "Eligible", ["All stated eligibility criteria match your student profile."]


def evaluate_with_memory(job: dict, profile: StudentProfile | None, memory_ctx: dict) -> dict:
    """Deterministic eligibility analysis returning structured criteria breakdown, evidence completeness, and score."""
    matched: list[str] = []
    failed: list[str] = []
    missing: list[str] = []
    skill_gaps = memory_ctx.get("skill_gaps", [])
    matching_skills = memory_ctx.get("matching_skills", [])
    source_refs = list(job.get("source_references") or [])

    if not profile or not (profile.degree or profile.department or profile.graduation_year or profile.cgpa is not None):
        missing.append("Complete your student profile before eligibility can be assessed.")
        analysis = EligibilityAnalysisSchema(
            decision="NEEDS_VERIFICATION",
            eligibility_status="Needs verification",
            explanation="Student profile is incomplete; cannot verify criteria.",
            reasons=missing,
            matched_criteria=[],
            failed_criteria=[],
            missing_criteria=missing,
            skill_gaps=skill_gaps,
            evidence_completeness=0.0,
            source_references=source_refs,
            match_score=30,
            routed_bucket="needs_verification",
        )
        return analysis.model_dump()

    # Check 1: Graduation batch
    if job.get("graduation_batch") is None:
        missing.append("Graduation batch requirement is not stated.")
    elif profile.graduation_year is None:
        missing.append("Your graduation year is missing from the profile.")
    elif job["graduation_batch"] != profile.graduation_year:
        failed.append(f"Required graduation batch: {job['graduation_batch']}; your batch: {profile.graduation_year}.")
    else:
        matched.append(f"Graduation batch matches ({profile.graduation_year}).")

    # Check 2: Minimum CGPA
    if job.get("minimum_cgpa") is None:
        missing.append("Minimum CGPA requirement is not stated.")
    elif profile.cgpa is None:
        missing.append("Your CGPA is missing from the profile.")
    elif profile.cgpa < job["minimum_cgpa"]:
        failed.append(f"Minimum CGPA is {job['minimum_cgpa']}; your CGPA is {profile.cgpa}.")
    else:
        matched.append(f"CGPA meets minimum ({profile.cgpa} >= {job['minimum_cgpa']}).")

    # Check 3: Degree
    degree = job.get("degree_requirement")
    if degree:
        if not profile.degree:
            missing.append("Your degree is missing from the profile.")
        elif profile.degree.lower() not in degree.lower() and degree.lower() not in profile.degree.lower():
            failed.append(f"Degree requirement '{degree}' does not match your degree '{profile.degree}'.")
        else:
            matched.append(f"Degree matches ({profile.degree}).")
    else:
        missing.append("Degree requirement is not stated.")

    # Check 4: Department
    dept = job.get("department_requirement")
    if dept:
        if not profile.department:
            missing.append("Your department is missing from the profile.")
        elif profile.department.lower() not in dept.lower() and dept.lower() not in profile.department.lower():
            failed.append(f"Department requirement '{dept}' does not match your department '{profile.department}'.")
        else:
            matched.append(f"Department matches ({profile.department}).")

    # Check 5: Backlog restriction
    backlog_limit = job.get("backlog_restriction")
    if backlog_limit is not None:
        student_backlogs = getattr(profile, "active_backlogs", 0) or 0
        if student_backlogs > backlog_limit:
            failed.append(f"Maximum allowed active backlogs: {backlog_limit}; your active backlogs: {student_backlogs}.")
        else:
            matched.append(f"Backlog policy satisfied ({student_backlogs} <= {backlog_limit}).")

    if job.get("contradictions"):
        missing.extend(job["contradictions"])

    total_checks = max(1, len(matched) + len(failed) + len(missing))
    evidence_completeness = round((len(matched) + len(failed)) / total_checks, 2)

    if failed:
        decision = "NOT_ELIGIBLE"
        status = "Not eligible"
        bucket = "not_eligible"
        reasons = failed + missing
        explanation = f"Failed {len(failed)} eligibility check(s)."
        score = 15
    elif missing:
        decision = "NEEDS_VERIFICATION"
        status = "Needs verification"
        bucket = "needs_verification"
        reasons = missing
        explanation = f"{len(missing)} requirement(s) missing or ambiguous; manual verification needed."
        score = 50
    else:
        decision = "ELIGIBLE"
        status = "Eligible"
        bucket = "eligible"
        reasons = ["All stated eligibility criteria match your student profile."]
        explanation = f"All {len(matched)} stated eligibility checks matched deterministically."
        score = 75

    total_skills = len(skill_gaps) + len(matching_skills)
    if total_skills > 0:
        score += round(15 * (len(matching_skills) / total_skills))
    elif status == "Eligible":
        score += 10
    if memory_ctx.get("role_match"):
        score += 5
    if memory_ctx.get("location_match"):
        score += 5
    score = max(0, min(100, score))

    analysis = EligibilityAnalysisSchema(
        decision=decision,
        eligibility_status=status,
        explanation=explanation,
        reasons=reasons,
        matched_criteria=matched,
        failed_criteria=failed,
        missing_criteria=missing,
        skill_gaps=skill_gaps,
        evidence_completeness=evidence_completeness,
        source_references=source_refs,
        match_score=score,
        routed_bucket=bucket,
    )
    return analysis.model_dump()
