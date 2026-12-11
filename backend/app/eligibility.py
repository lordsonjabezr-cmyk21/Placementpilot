from .models import StudentProfile

def evaluate(job: dict, profile: StudentProfile | None) -> tuple[str, list[str]]:
    if not profile or not (profile.degree or profile.department or profile.graduation_year or profile.cgpa is not None):
        return "Needs verification", ["Complete your student profile before eligibility can be assessed."]
    failures, unknown = [], []
    if job.get("graduation_batch") is None: unknown.append("Graduation batch requirement is not stated.")
    elif profile.graduation_year is None: unknown.append("Your graduation year is missing from the profile.")
    elif job["graduation_batch"] != profile.graduation_year: failures.append(f"Required graduation batch: {job['graduation_batch']}; your batch: {profile.graduation_year}.")
    if job.get("minimum_cgpa") is None: unknown.append("Minimum CGPA requirement is not stated.")
    elif profile.cgpa is None: unknown.append("Your CGPA is missing from the profile.")
    elif profile.cgpa < job["minimum_cgpa"]: failures.append(f"Minimum CGPA is {job['minimum_cgpa']}; your CGPA is {profile.cgpa}.")
    degree = job.get("degree_requirement")
    if degree:
        if not profile.degree: unknown.append("Your degree is missing from the profile.")
        elif profile.degree.lower() not in degree.lower() and degree.lower() not in profile.degree.lower(): failures.append(f"Degree requirement '{degree}' does not match your degree '{profile.degree}'.")
    else: unknown.append("Degree requirement is not stated.")
    dept = job.get("department_requirement")
    if dept:
        if not profile.department: unknown.append("Your department is missing from the profile.")
        elif profile.department.lower() not in dept.lower() and dept.lower() not in profile.department.lower(): failures.append(f"Department requirement '{dept}' does not match your department '{profile.department}'.")
    if failures: return "Not eligible", failures + unknown
    if unknown: return "Needs verification", unknown
    return "Eligible", ["All stated eligibility criteria match your student profile."]
