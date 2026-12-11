from datetime import date
from app.extraction import parse_rules, validate_extraction, read_document
import fitz, io
from docx import Document
from app.eligibility import evaluate
from app.automation import calendar_ics, draft_email, create_reminders
from app.models import StudentProfile, Opportunity, Reminder
from app.database import Base

NOTICE="""Company: Northstar Technologies\nJob Role: Graduate Software Engineer\nDegree: B.Tech\nDepartment: Information Technology\nGraduation Batch: 2027\nMinimum CGPA: 7.0\nSalary: 8 LPA\nJob Location: Chennai\nApplication Deadline: 20-12-2026\nApplication Link: https://example.com/apply\nSkills: Python, Java, SQL, Git\nRequired Documents: Resume, Transcript"""

def test_rules_extraction():
    job=parse_rules(NOTICE)
    assert job['company']=='Northstar Technologies'
    assert job['role']=='Graduate Software Engineer'
    assert job['graduation_batch']==2027 and job['minimum_cgpa']==7.0
    assert job['deadline']=='2026-12-20'
    assert 'python' in job['required_skills']

def test_validation_rejects_invalid_cgpa():
    data=parse_rules(NOTICE); data['minimum_cgpa']=12
    try: validate_extraction(data)
    except ValueError: pass
    else: assert False, 'Expected invalid CGPA to fail'

def test_eligibility_match_and_missing_data():
    p=StudentProfile(degree='B.Tech',department='Information Technology',graduation_year=2027,cgpa=8.0,technical_skills=['Python'])
    job=parse_rules(NOTICE)
    assert evaluate(job,p)[0]=='Eligible'
    job['minimum_cgpa']=None
    assert evaluate(job,p)[0]=='Needs verification'

def test_eligibility_failure():
    p=StudentProfile(degree='B.Tech',department='IT',graduation_year=2026,cgpa=6.5)
    assert evaluate(parse_rules(NOTICE),p)[0]=='Not eligible'

def test_ics_and_email():
    o=Opportunity(id=1,company='Northstar',role='Engineer',deadline=date(2026,12,20),application_url='https://example.com')
    ics=calendar_ics(o)
    assert 'BEGIN:VCALENDAR' in ics and 'DTSTART;VALUE=DATE:20261220' in ics
    subject,body=draft_email(o,None)
    assert 'Northstar' in subject and 'Hiring Team' in body

def test_api_complete_workflow_and_duplicate(client):
    profile={"degree":"B.Tech","department":"Information Technology","graduation_year":2027,"cgpa":8.0,"technical_skills":["Python","Java"],"preferred_roles":[],"preferred_locations":[]}
    assert client.put('/api/profile',json=profile).status_code==200
    first=client.post('/api/process/text',json={"text":NOTICE,"source_name":"demo.txt"})
    assert first.status_code==200, first.text
    data=first.json()
    assert data['opportunity']['eligibility_status']=='Eligible'
    assert data['report']['metrics']['tracker_created']==1
    assert data['report']['metrics']['emails_drafted']==1
    second=client.post('/api/process/text',json={"text":NOTICE,"source_name":"demo.txt"})
    assert second.status_code==200
    assert second.json()['report']['metrics']['tracker_updated']==1
    assert len(client.get('/api/opportunities').json())==1
    assert len(client.get('/api/emails').json())==2
    assert len(client.get('/api/reminders').json())>=1
    assert client.get('/api/opportunities/1/calendar').status_code==200

def test_missing_company_or_role_is_rejected(client):
    r=client.post('/api/process/text',json={"text":"A generic placement announcement with enough text but no clear employer or job role."})
    assert r.status_code==422

def test_status_update(client):
    client.put('/api/profile',json={"degree":"B.Tech","department":"IT","graduation_year":2027,"cgpa":8.0})
    r=client.post('/api/process/text',json={"text":NOTICE})
    oid=r.json()['opportunity']['id']
    updated=client.patch(f'/api/opportunities/{oid}',json={"application_status":"Applied","notes":"Submitted through campus portal"})
    assert updated.status_code==200 and updated.json()['application_status']=='Applied'


def test_pdf_and_docx_extraction():
    pdf=fitz.open(); page=pdf.new_page(); page.insert_text((72,72), "Company: Sample Systems\nJob Role: Junior Developer")
    pdf_bytes=pdf.tobytes()
    assert "Sample Systems" in read_document("notice.pdf",pdf_bytes)
    doc=Document(); doc.add_paragraph("Company: Sample Systems"); doc.add_paragraph("Job Role: Junior Developer")
    stream=io.BytesIO(); doc.save(stream)
    extracted=read_document("notice.docx",stream.getvalue())
    assert "Junior Developer" in extracted

def test_upload_endpoint_accepts_txt(client):
    response=client.post('/api/process/upload',files={'file':('notice.txt',NOTICE.encode(),'text/plain')})
    assert response.status_code==200, response.text
    assert response.json()['opportunity']['company']=='Northstar Technologies'
