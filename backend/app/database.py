from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from .config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def ensure_schema_columns(target_engine=engine):
    """Lightweight SQLite column migration so existing DB files get new columns safely."""
    migrations = {
        "student_profiles": {
            "active_backlogs": "INTEGER DEFAULT 0",
            "updated_at": "DATETIME",
        },
        "opportunities": {
            "source_document_id": "INTEGER",
            "backlog_restriction": "INTEGER",
            "recruiter_email": "VARCHAR(255)",
            "matched_criteria": "JSON DEFAULT '[]'",
            "failed_criteria": "JSON DEFAULT '[]'",
            "missing_criteria": "JSON DEFAULT '[]'",
            "evidence_completeness": "FLOAT DEFAULT 0.0",
            "source_references": "JSON DEFAULT '[]'",
            "contradictions": "JSON DEFAULT '[]'",
            "match_score": "INTEGER DEFAULT 0",
            "skill_gaps": "JSON DEFAULT '[]'",
            "routed_bucket": "VARCHAR(40) DEFAULT 'needs_verification'",
            "calendar_file": "VARCHAR(255)",
            "archived_file": "VARCHAR(500)",
            "updated_at": "DATETIME",
        },
        "reminders": {
            "notified": "BOOLEAN DEFAULT 0",
            "retry_count": "INTEGER DEFAULT 0",
            "last_error": "TEXT",
            "next_retry_at": "DATETIME",
        },
        "email_drafts": {
            "recipient_email": "VARCHAR(255)",
            "version": "INTEGER DEFAULT 1",
            "content_hash": "VARCHAR(64) DEFAULT ''",
            "delivery_status": "VARCHAR(40) DEFAULT 'AWAITING_APPROVAL'",
            "last_error": "TEXT",
            "artifact_path": "VARCHAR(500)",
            "approved_at": "DATETIME",
            "sent_at": "DATETIME",
            "updated_at": "DATETIME",
        },
        "workflow_runs": {
            "source_document_id": "INTEGER",
            "trigger": "VARCHAR(40) DEFAULT 'manual_text'",
            "observed_summary": "TEXT DEFAULT ''",
            "understood_summary": "TEXT DEFAULT ''",
            "decision_summary": "TEXT DEFAULT ''",
            "plan": "JSON DEFAULT '[]'",
            "tool_calls": "JSON DEFAULT '[]'",
            "routing_decisions": "JSON DEFAULT '[]'",
            "safety_flags": "JSON DEFAULT '[]'",
            "memory_notes": "JSON DEFAULT '[]'",
        },
    }
    inspector = inspect(target_engine)
    existing_tables = set(inspector.get_table_names())
    with target_engine.begin() as conn:
        for table, cols in migrations.items():
            if table not in existing_tables:
                continue
            existing_cols = {c["name"] for c in inspector.get_columns(table)}
            for col_name, col_type in cols.items():
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}"))


def init_db(target_engine=engine):
    Base.metadata.create_all(bind=target_engine)
    ensure_schema_columns(target_engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
