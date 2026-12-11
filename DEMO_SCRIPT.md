# PlacementPilot — 3-minute demo script

## 0:00–0:20 | Problem
“Placement notices arrive in different formats. Students manually read requirements, check eligibility, track deadlines, set reminders and prepare application emails. PlacementPilot automates that workflow while keeping the student in control of external actions.”

## 0:20–0:45 | Student profile
Open **Student profile**. Use the synthetic demo profile:
- Degree: B.Tech
- Department: Information Technology
- Graduation year: 2027
- CGPA: 8.0
- Skills: Python, Java, SQL, Git, Linux

Save the profile.

## 0:45–1:20 | Intake and extraction
Open **Process notice**. Upload `backend/sample_data/sample_placement.txt`. Click **Run autopilot**. Show the extracted company, role, skills, degree, department, graduation batch, CGPA, salary, location, deadline and application URL.

## 1:20–1:50 | Eligibility and real actions
Show the eligibility decision and reasons. Open **Application tracker** to show the persisted record. Open **Reminders** to show reminders generated from the confirmed deadline, then download the `.ics` event. Optionally process the same notice again to demonstrate duplicate prevention and record update.

## 1:50–2:20 | Human approval
Open **Email assistant**. Review and edit the generated email, then copy it. Explain that PlacementPilot never sends the email or submits a job application automatically.

## 2:20–2:50 | Audit and measurable value
Open **Automation history** and show the action log. Return to the workflow report to show the measured processing duration and actual action counts. The report's 8-minute manual baseline is an illustrative estimate only; do not call it a measured benchmark. For a valid before/after claim, time a manual run using the same notice and replace the estimate with that measured baseline.

## 2:50–3:00 | Close
“One placement notice becomes a validated opportunity, an explainable eligibility decision, a tracker record, reminders, a calendar event and a reviewable email draft—with the student approving every external action.”
