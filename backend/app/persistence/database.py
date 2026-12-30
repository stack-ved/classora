"""Dual-backend (SQLite + PostgreSQL) connection management, pooling, and transactions.

- SQLite (`sqlite3`) remains the default for offline development and unit/integration tests.
- PostgreSQL (`psycopg` v3 + `psycopg_pool`) activates ONLY when explicitly configured via
  `DATABASE_URL` (and `DATABASE_BACKEND != 'sqlite'`).
- Configured safely for Supabase Supavisor transaction pooling (`prepare_threshold=None`,
  `min_size=1`, `max_size=5`, `row_factory=dict_row`).
- Never stores raw uploaded document bytes; never exposes credentials in errors or logs.
"""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Literal

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core.config import BACKEND_ROOT, Settings

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS assignments (
    assignment_id TEXT PRIMARY KEY,
    teacher_id TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT 'Mathematics',
    topic TEXT NOT NULL DEFAULT '',
    assessment_instructions TEXT NOT NULL DEFAULT '',
    academic_year TEXT NOT NULL DEFAULT '2026-2027',
    questions_json TEXT NOT NULL,
    total_max_marks REAL NOT NULL CHECK (total_max_marks > 0),
    rubric_version_id TEXT,
    classroom_id TEXT,
    created_at TEXT NOT NULL,
    published_at TEXT,
    due_at TEXT,
    due_timezone TEXT NOT NULL DEFAULT 'Asia/Kathmandu',
    allow_late_submissions INTEGER NOT NULL DEFAULT 0 CHECK (allow_late_submissions IN (0, 1)),
    allow_resubmission INTEGER NOT NULL DEFAULT 0 CHECK (allow_resubmission IN (0, 1)),
    status TEXT NOT NULL CHECK (status IN ('draft', 'open', 'closed', 'archived')),
    source_document_ref TEXT
);

CREATE INDEX IF NOT EXISTS idx_assignments_teacher_id
    ON assignments (teacher_id);
CREATE INDEX IF NOT EXISTS idx_assignments_status
    ON assignments (status);
CREATE INDEX IF NOT EXISTS idx_assignments_classroom_id
    ON assignments (classroom_id);

CREATE TABLE IF NOT EXISTS submissions (
    submission_id TEXT PRIMARY KEY,
    assignment_id TEXT NOT NULL REFERENCES assignments(assignment_id) ON DELETE RESTRICT,
    student_id TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    document_metadata_json TEXT NOT NULL,
    document_ref TEXT,
    status TEXT NOT NULL CHECK (
        status IN (
            'submitted',
            'processing',
            'ready_for_teacher_review',
            'needs_manual_transcription',
            'evaluation_unavailable',
            'review_in_progress',
            'reviewed',
            'released'
        )
    ),
    provisional_evaluation_json TEXT,
    analysis_evidence_json TEXT,
    active_reviewer_id TEXT,
    is_late INTEGER NOT NULL DEFAULT 0 CHECK (is_late IN (0, 1)),
    classroom_id TEXT,
    academic_year TEXT NOT NULL DEFAULT '2026-2027',
    version_number INTEGER NOT NULL DEFAULT 1 CHECK (version_number >= 1),
    previous_versions_json TEXT NOT NULL DEFAULT '[]',
    UNIQUE (assignment_id, student_id)
);

CREATE INDEX IF NOT EXISTS idx_submissions_assignment_id
    ON submissions (assignment_id);
CREATE INDEX IF NOT EXISTS idx_submissions_student_id
    ON submissions (student_id);
CREATE INDEX IF NOT EXISTS idx_submissions_status
    ON submissions (status);

CREATE TABLE IF NOT EXISTS teacher_reviews (
    review_id TEXT PRIMARY KEY,
    submission_id TEXT NOT NULL UNIQUE REFERENCES submissions(submission_id) ON DELETE RESTRICT,
    teacher_id TEXT NOT NULL,
    ocr_corrections_json TEXT NOT NULL,
    question_adjustments_json TEXT NOT NULL,
    confirmed_total_marks REAL NOT NULL CHECK (confirmed_total_marks >= 0),
    max_marks REAL NOT NULL CHECK (max_marks > 0 AND confirmed_total_marks <= max_marks + 1e-9),
    teacher_feedback TEXT NOT NULL,
    structured_feedback_json TEXT,
    reviewed_at TEXT NOT NULL,
    is_approved INTEGER NOT NULL CHECK (is_approved IN (0, 1)),
    approved_at TEXT,
    is_released INTEGER NOT NULL CHECK (is_released IN (0, 1)),
    released_at TEXT,
    CHECK (
        (is_approved = 0 AND approved_at IS NULL)
        OR (is_approved = 1 AND approved_at IS NOT NULL)
    ),
    CHECK (
        (is_released = 0 AND released_at IS NULL)
        OR (is_released = 1 AND is_approved = 1 AND released_at IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_teacher_reviews_teacher_id
    ON teacher_reviews (teacher_id);

CREATE TABLE IF NOT EXISTS released_results (
    submission_id TEXT PRIMARY KEY REFERENCES submissions(submission_id) ON DELETE RESTRICT,
    assignment_id TEXT NOT NULL REFERENCES assignments(assignment_id) ON DELETE RESTRICT,
    student_id TEXT NOT NULL,
    confirmed_total_marks REAL NOT NULL CHECK (confirmed_total_marks >= 0),
    max_marks REAL NOT NULL CHECK (max_marks > 0 AND confirmed_total_marks <= max_marks + 1e-9),
    question_results_json TEXT NOT NULL,
    teacher_feedback TEXT NOT NULL,
    reviewed_by_teacher_id TEXT NOT NULL,
    released_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_released_results_student_id
    ON released_results (student_id);
CREATE INDEX IF NOT EXISTS idx_released_results_assignment_id
    ON released_results (assignment_id);

CREATE TABLE IF NOT EXISTS student_profiles (
    seq_num INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id TEXT NOT NULL UNIQUE,
    actor_id TEXT NOT NULL UNIQUE,
    student_code TEXT NOT NULL UNIQUE,
    public_student_id TEXT UNIQUE,
    display_name TEXT NOT NULL,
    full_name TEXT,
    email TEXT,
    roll_number TEXT,
    academic_level TEXT,
    class_name TEXT,
    section TEXT,
    academic_year TEXT NOT NULL DEFAULT '2026-2027',
    institution TEXT NOT NULL DEFAULT 'Classora Academy',
    admission_number TEXT,
    photo_url TEXT,
    photo_storage_ref TEXT,
    guardian_verification_status TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_student_profiles_actor_id
    ON student_profiles (actor_id);
CREATE INDEX IF NOT EXISTS idx_student_profiles_student_code
    ON student_profiles (student_code);

CREATE TABLE IF NOT EXISTS classrooms (
    classroom_id TEXT PRIMARY KEY,
    teacher_id TEXT NOT NULL,
    teacher_name TEXT NOT NULL,
    name TEXT NOT NULL,
    subject TEXT NOT NULL,
    grade_level TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    invitation_code TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK (status IN ('active', 'inactive')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_classrooms_teacher_id
    ON classrooms (teacher_id);
CREATE INDEX IF NOT EXISTS idx_classrooms_invitation_code
    ON classrooms (invitation_code);
CREATE INDEX IF NOT EXISTS idx_classrooms_status
    ON classrooms (status);

CREATE TABLE IF NOT EXISTS classroom_memberships (
    membership_id TEXT PRIMARY KEY,
    classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id) ON DELETE RESTRICT,
    student_profile_id TEXT NOT NULL REFERENCES student_profiles(profile_id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK (status IN ('active', 'removed')),
    enrolled_by_teacher_id TEXT,
    enrolled_at TEXT NOT NULL,
    UNIQUE (classroom_id, student_profile_id)
);

CREATE INDEX IF NOT EXISTS idx_classroom_memberships_classroom_id
    ON classroom_memberships (classroom_id);
CREATE INDEX IF NOT EXISTS idx_classroom_memberships_student_profile_id
    ON classroom_memberships (student_profile_id);

CREATE TABLE IF NOT EXISTS student_notifications (
    notification_id TEXT PRIMARY KEY,
    student_actor_id TEXT NOT NULL,
    classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id) ON DELETE RESTRICT,
    classroom_name TEXT NOT NULL,
    assignment_id TEXT NOT NULL REFERENCES assignments(assignment_id) ON DELETE RESTRICT,
    assignment_title TEXT NOT NULL,
    due_at TEXT,
    link_path TEXT NOT NULL,
    message TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at TEXT NOT NULL,
    read_at TEXT,
    UNIQUE (student_actor_id, assignment_id)
);

CREATE INDEX IF NOT EXISTS idx_notifications_student_actor_id
    ON student_notifications (student_actor_id);
CREATE INDEX IF NOT EXISTS idx_notifications_assignment_id
    ON student_notifications (assignment_id);

CREATE TABLE IF NOT EXISTS user_roles (
    user_id TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('student', 'teacher', 'guardian', 'administrator')),
    assigned_by TEXT NOT NULL,
    assigned_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_user_roles_role
    ON user_roles (role);

CREATE TABLE IF NOT EXISTS practical_assessments (
    practical_id TEXT PRIMARY KEY,
    classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id) ON DELETE RESTRICT,
    teacher_id TEXT NOT NULL,
    title TEXT NOT NULL,
    subject TEXT NOT NULL,
    academic_year TEXT NOT NULL DEFAULT '2026-2027',
    exam_date TEXT NOT NULL,
    criteria_json TEXT NOT NULL,
    total_max_marks REAL NOT NULL CHECK (total_max_marks > 0),
    status TEXT NOT NULL CHECK (status IN ('draft', 'open', 'completed')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_practical_assessments_classroom_id
    ON practical_assessments (classroom_id);
CREATE INDEX IF NOT EXISTS idx_practical_assessments_teacher_id
    ON practical_assessments (teacher_id);

CREATE TABLE IF NOT EXISTS practical_marks (
    mark_id TEXT PRIMARY KEY,
    practical_id TEXT NOT NULL REFERENCES practical_assessments(practical_id) ON DELETE RESTRICT,
    classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id) ON DELETE RESTRICT,
    student_profile_id TEXT NOT NULL REFERENCES student_profiles(profile_id) ON DELETE RESTRICT,
    student_actor_id TEXT NOT NULL,
    academic_year TEXT NOT NULL DEFAULT '2026-2027',
    criterion_marks_json TEXT NOT NULL,
    total_marks REAL CHECK (total_marks IS NULL OR total_marks >= 0),
    max_marks REAL NOT NULL CHECK (max_marks > 0),
    remarks TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('draft', 'approved')),
    teacher_id TEXT NOT NULL,
    approved_by TEXT,
    approved_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (practical_id, student_profile_id)
);

CREATE INDEX IF NOT EXISTS idx_practical_marks_student_profile_id
    ON practical_marks (student_profile_id);
CREATE INDEX IF NOT EXISTS idx_practical_marks_practical_id
    ON practical_marks (practical_id);

CREATE TABLE IF NOT EXISTS student_guardian_links (
    link_id TEXT PRIMARY KEY,
    student_profile_id TEXT NOT NULL REFERENCES student_profiles(profile_id) ON DELETE RESTRICT,
    guardian_name TEXT NOT NULL,
    guardian_email TEXT NOT NULL,
    relationship TEXT NOT NULL DEFAULT 'Guardian',
    guardian_actor_id TEXT,
    is_verified INTEGER NOT NULL DEFAULT 1 CHECK (is_verified IN (0, 1)),
    whatsapp_phone_e164 TEXT,
    is_whatsapp_verified INTEGER NOT NULL DEFAULT 0 CHECK (is_whatsapp_verified IN (0, 1)),
    whatsapp_consent_granted INTEGER NOT NULL DEFAULT 0 CHECK (whatsapp_consent_granted IN (0, 1)),
    whatsapp_consent_timestamp TEXT,
    whatsapp_consent_withdrawn_at TEXT,
    pending_whatsapp_phone_e164 TEXT,
    whatsapp_verification_code_hash TEXT,
    whatsapp_verification_expires_at TEXT,
    notify_email INTEGER NOT NULL DEFAULT 1 CHECK (notify_email IN (0, 1)),
    notify_whatsapp INTEGER NOT NULL DEFAULT 1 CHECK (notify_whatsapp IN (0, 1)),
    notify_assignment_published INTEGER NOT NULL DEFAULT 1 CHECK (notify_assignment_published IN (0, 1)),
    notify_deadline_reminders INTEGER NOT NULL DEFAULT 1 CHECK (notify_deadline_reminders IN (0, 1)),
    notify_deadline_changes INTEGER NOT NULL DEFAULT 1 CHECK (notify_deadline_changes IN (0, 1)),
    linked_by_teacher_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (student_profile_id, guardian_email)
);

CREATE INDEX IF NOT EXISTS idx_guardian_links_student_profile_id
    ON student_guardian_links (student_profile_id);

CREATE TABLE IF NOT EXISTS academic_reports (
    report_id TEXT PRIMARY KEY,
    student_profile_id TEXT NOT NULL REFERENCES student_profiles(profile_id) ON DELETE RESTRICT,
    student_actor_id TEXT NOT NULL,
    classroom_id TEXT,
    academic_year TEXT NOT NULL,
    generated_by_teacher_id TEXT NOT NULL,
    teacher_remarks TEXT NOT NULL DEFAULT '',
    report_snapshot_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_academic_reports_student_profile_id
    ON academic_reports (student_profile_id);

CREATE TABLE IF NOT EXISTS report_shares (
    share_id TEXT PRIMARY KEY,
    report_id TEXT NOT NULL REFERENCES academic_reports(report_id) ON DELETE RESTRICT,
    guardian_link_id TEXT NOT NULL REFERENCES student_guardian_links(link_id) ON DELETE RESTRICT,
    share_token TEXT NOT NULL UNIQUE,
    shared_by_teacher_id TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    access_count INTEGER NOT NULL DEFAULT 0,
    last_accessed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_report_shares_report_id
    ON report_shares (report_id);
CREATE INDEX IF NOT EXISTS idx_report_shares_token
    ON report_shares (share_token);

CREATE TABLE IF NOT EXISTS academic_record_audit_logs (
    audit_id TEXT PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    student_profile_id TEXT,
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    previous_value_json TEXT,
    new_value_json TEXT,
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_entity
    ON academic_record_audit_logs (entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_student
    ON academic_record_audit_logs (student_profile_id);

CREATE TABLE IF NOT EXISTS guardian_email_verifications (
    id TEXT PRIMARY KEY,
    student_user_id TEXT NOT NULL,
    student_profile_id TEXT REFERENCES student_profiles(profile_id) ON DELETE RESTRICT,
    guardian_name TEXT NOT NULL,
    guardian_email TEXT NOT NULL,
    guardian_whatsapp_e164 TEXT,
    whatsapp_consent_granted INTEGER NOT NULL DEFAULT 0 CHECK (whatsapp_consent_granted IN (0, 1)),
    whatsapp_consent_timestamp TEXT,
    token_hash TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK (
        status IN (
            'pending_guardian_verification',
            'guardian_verified',
            'verification_expired',
            'verification_failed',
            'guardian_email_change_pending',
            'invalidated'
        )
    ),
    expires_at TEXT NOT NULL,
    verified_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_guardian_verifications_student
    ON guardian_email_verifications (student_user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_guardian_verifications_token_hash
    ON guardian_email_verifications (token_hash);

CREATE TABLE IF NOT EXISTS teacher_timetable_entries (
    entry_id TEXT PRIMARY KEY,
    teacher_id TEXT NOT NULL,
    classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id) ON DELETE RESTRICT,
    subject TEXT NOT NULL,
    grade_level TEXT NOT NULL,
    day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 0 AND 6),
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    room TEXT NOT NULL DEFAULT '',
    lesson_topic TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled', 'completed', 'cancelled')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_timetable_teacher_day
    ON teacher_timetable_entries (teacher_id, day_of_week, start_time);

CREATE TABLE IF NOT EXISTS classroom_attendance_sessions (
    session_id TEXT PRIMARY KEY,
    classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id) ON DELETE RESTRICT,
    teacher_id TEXT NOT NULL,
    attendance_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed' CHECK (status IN ('draft', 'completed')),
    created_by TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (classroom_id, attendance_date)
);

CREATE INDEX IF NOT EXISTS idx_attendance_sessions_teacher_date
    ON classroom_attendance_sessions (teacher_id, attendance_date);

CREATE TABLE IF NOT EXISTS classroom_attendance_records (
    record_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES classroom_attendance_sessions(session_id) ON DELETE CASCADE,
    classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id) ON DELETE RESTRICT,
    student_profile_id TEXT NOT NULL REFERENCES student_profiles(profile_id) ON DELETE RESTRICT,
    attendance_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('present', 'absent', 'late')),
    note TEXT NOT NULL DEFAULT '',
    recorded_by TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (classroom_id, student_profile_id, attendance_date)
);

CREATE INDEX IF NOT EXISTS idx_attendance_records_class_date
    ON classroom_attendance_records (classroom_id, attendance_date);
CREATE INDEX IF NOT EXISTS idx_attendance_records_student
    ON classroom_attendance_records (student_profile_id, attendance_date);

CREATE TABLE IF NOT EXISTS lesson_progress_records (
    lesson_id TEXT PRIMARY KEY,
    classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id) ON DELETE RESTRICT,
    teacher_id TEXT NOT NULL,
    subject TEXT NOT NULL,
    topic TEXT NOT NULL,
    learning_objective TEXT NOT NULL DEFAULT '',
    planned_date TEXT NOT NULL,
    completed_date TEXT,
    status TEXT NOT NULL DEFAULT 'not_started' CHECK (status IN ('not_started', 'in_progress', 'completed')),
    teacher_notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lesson_progress_teacher_class
    ON lesson_progress_records (teacher_id, classroom_id, planned_date);

CREATE TABLE IF NOT EXISTS teacher_daily_notes (
    note_id TEXT PRIMARY KEY,
    teacher_id TEXT NOT NULL,
    classroom_id TEXT REFERENCES classrooms(classroom_id) ON DELETE RESTRICT,
    student_profile_id TEXT REFERENCES student_profiles(profile_id) ON DELETE RESTRICT,
    note_date TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'observation' CHECK (
        category IN (
            'observation',
            'revision',
            'student_support',
            'guardian_followup',
            'lesson_prep',
            'general'
        )
    ),
    content TEXT NOT NULL,
    is_private INTEGER NOT NULL DEFAULT 1 CHECK (is_private IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_teacher_notes_teacher_date
    ON teacher_daily_notes (teacher_id, note_date);

CREATE TABLE IF NOT EXISTS teacher_follow_ups (
    followup_id TEXT PRIMARY KEY,
    teacher_id TEXT NOT NULL,
    classroom_id TEXT REFERENCES classrooms(classroom_id) ON DELETE RESTRICT,
    student_profile_id TEXT REFERENCES student_profiles(profile_id) ON DELETE RESTRICT,
    signal_key TEXT,
    title TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    due_date TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'completed', 'dismissed')),
    completed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_teacher_followups_teacher_status
    ON teacher_follow_ups (teacher_id, status, due_date);

CREATE TABLE IF NOT EXISTS student_attention_acknowledgements (
    ack_id TEXT PRIMARY KEY,
    teacher_id TEXT NOT NULL,
    student_profile_id TEXT NOT NULL REFERENCES student_profiles(profile_id) ON DELETE RESTRICT,
    classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id) ON DELETE RESTRICT,
    signal_key TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('acknowledged', 'dismissed', 'followup_created')),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (teacher_id, signal_key)
);

CREATE INDEX IF NOT EXISTS idx_attention_ack_teacher
    ON student_attention_acknowledgements (teacher_id, signal_key);

CREATE TABLE IF NOT EXISTS guardian_notifications (
    notification_id TEXT PRIMARY KEY,
    assignment_id TEXT NOT NULL REFERENCES assignments(assignment_id) ON DELETE RESTRICT,
    student_profile_id TEXT NOT NULL REFERENCES student_profiles(profile_id) ON DELETE RESTRICT,
    guardian_link_id TEXT NOT NULL REFERENCES student_guardian_links(link_id) ON DELETE RESTRICT,
    channel TEXT NOT NULL CHECK (channel IN ('email', 'whatsapp')),
    recipient_ref TEXT NOT NULL,
    notification_type TEXT NOT NULL CHECK (
        notification_type IN (
            'assignment_published',
            'assignment_deadline_changed',
            'assignment_deadline_reminder'
        )
    ),
    event_key TEXT NOT NULL DEFAULT 'published',
    status TEXT NOT NULL CHECK (
        status IN (
            'PENDING',
            'PROCESSING',
            'ACCEPTED',
            'DELIVERED',
            'FAILED',
            'NOT_CONFIGURED',
            'SKIPPED'
        )
    ),
    provider_name TEXT,
    provider_message_id TEXT,
    failure_reason TEXT NOT NULL DEFAULT '',
    is_permanent_failure INTEGER NOT NULL DEFAULT 0 CHECK (is_permanent_failure IN (0, 1)),
    retry_count INTEGER NOT NULL DEFAULT 0 CHECK (retry_count >= 0),
    created_at TEXT NOT NULL,
    sent_at TEXT,
    delivered_at TEXT,
    updated_at TEXT NOT NULL,
    UNIQUE (assignment_id, guardian_link_id, channel, notification_type, event_key)
);

CREATE INDEX IF NOT EXISTS idx_guardian_notif_assignment
    ON guardian_notifications (assignment_id, channel, status);
CREATE INDEX IF NOT EXISTS idx_guardian_notif_provider_msg
    ON guardian_notifications (provider_message_id);

CREATE TABLE IF NOT EXISTS assignment_reminders (
    reminder_id TEXT PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    assignment_id TEXT NOT NULL REFERENCES assignments(assignment_id) ON DELETE RESTRICT,
    student_profile_id TEXT NOT NULL REFERENCES student_profiles(profile_id) ON DELETE RESTRICT,
    student_actor_id TEXT NOT NULL,
    guardian_link_id TEXT REFERENCES student_guardian_links(link_id) ON DELETE SET NULL,
    reminder_type TEXT NOT NULL CHECK (reminder_type IN ('before_deadline', 'after_deadline')),
    scheduled_for TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('pending', 'processing', 'sent', 'failed', 'skipped', 'cancelled')
    ),
    is_excused INTEGER NOT NULL DEFAULT 0 CHECK (is_excused IN (0, 1)),
    recipient_masked TEXT,
    provider_name TEXT,
    failure_reason TEXT,
    is_permanent_failure INTEGER NOT NULL DEFAULT 0 CHECK (is_permanent_failure IN (0, 1)),
    retry_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    sent_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_assignment_reminders_due
    ON assignment_reminders (status, scheduled_for);
CREATE INDEX IF NOT EXISTS idx_assignment_reminders_assignment
    ON assignment_reminders (assignment_id);
CREATE INDEX IF NOT EXISTS idx_assignment_reminders_student
    ON assignment_reminders (student_profile_id);

CREATE TABLE IF NOT EXISTS ai_evaluation_jobs (
    job_id TEXT PRIMARY KEY,
    submission_id TEXT NOT NULL REFERENCES submissions(submission_id) ON DELETE RESTRICT,
    assignment_id TEXT NOT NULL REFERENCES assignments(assignment_id) ON DELETE RESTRICT,
    student_actor_id TEXT NOT NULL,
    student_profile_id TEXT REFERENCES student_profiles(profile_id) ON DELETE SET NULL,
    teacher_id TEXT NOT NULL,
    classroom_id TEXT,
    subject TEXT NOT NULL DEFAULT 'Mathematics',
    attempt_number INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL CHECK (
        status IN (
            'queued', 'processing', 'completed', 'needs_review',
            'failed', 'teacher_review', 'approved', 'published'
        )
    ),
    model_name TEXT,
    extraction_json TEXT,
    error_message TEXT,
    is_permanent_failure INTEGER NOT NULL DEFAULT 0 CHECK (is_permanent_failure IN (0, 1)),
    retry_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    updated_at TEXT NOT NULL,
    UNIQUE (submission_id, attempt_number)
);

CREATE INDEX IF NOT EXISTS idx_ai_eval_jobs_status
    ON ai_evaluation_jobs (status, created_at);
CREATE INDEX IF NOT EXISTS idx_ai_eval_jobs_submission
    ON ai_evaluation_jobs (submission_id);
CREATE INDEX IF NOT EXISTS idx_ai_eval_jobs_assignment
    ON ai_evaluation_jobs (assignment_id);

CREATE TABLE IF NOT EXISTS ai_question_evaluations (
    eval_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES ai_evaluation_jobs(job_id) ON DELETE CASCADE,
    question_id TEXT NOT NULL,
    question_number TEXT NOT NULL,
    question_text TEXT NOT NULL,
    student_answer_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (
        status IN (
            'correct', 'partially_correct', 'incorrect',
            'unanswered', 'unreadable', 'needs_review'
        )
    ),
    suggested_marks REAL NOT NULL DEFAULT 0.0,
    max_marks REAL NOT NULL,
    math_verified INTEGER NOT NULL DEFAULT 0 CHECK (math_verified IN (0, 1)),
    math_verification_notes TEXT NOT NULL DEFAULT '',
    confidence REAL,
    mistake_diagnosis_json TEXT,
    marking_reasoning TEXT NOT NULL DEFAULT '',
    recommended_next_step TEXT NOT NULL DEFAULT '',
    is_uncertain INTEGER NOT NULL DEFAULT 0 CHECK (is_uncertain IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_q_evals_job
    ON ai_question_evaluations (job_id);

CREATE TABLE IF NOT EXISTS ai_feedback_reports (
    report_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL UNIQUE REFERENCES ai_evaluation_jobs(job_id) ON DELETE CASCADE,
    submission_id TEXT NOT NULL REFERENCES submissions(submission_id) ON DELETE RESTRICT,
    assignment_id TEXT NOT NULL REFERENCES assignments(assignment_id) ON DELETE RESTRICT,
    student_actor_id TEXT NOT NULL,
    overview_json TEXT NOT NULL,
    weaknesses_json TEXT NOT NULL DEFAULT '[]',
    strengths_json TEXT NOT NULL DEFAULT '[]',
    improvement_plan_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_teacher_reviews (
    review_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL UNIQUE REFERENCES ai_evaluation_jobs(job_id) ON DELETE CASCADE,
    submission_id TEXT NOT NULL REFERENCES submissions(submission_id) ON DELETE RESTRICT,
    teacher_id TEXT NOT NULL,
    review_status TEXT NOT NULL CHECK (
        review_status IN ('in_review', 'approved', 'rejected', 'published')
    ),
    teacher_question_overrides_json TEXT NOT NULL DEFAULT '{}',
    final_total_marks REAL,
    max_total_marks REAL NOT NULL DEFAULT 0.0,
    teacher_comments TEXT NOT NULL DEFAULT '',
    approved_at TEXT,
    published_at TEXT,
    guardian_notified_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_teacher_reviews_submission
    ON ai_teacher_reviews (submission_id);

CREATE TABLE IF NOT EXISTS ai_evaluation_audit_logs (
    audit_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES ai_evaluation_jobs(job_id) ON DELETE CASCADE,
    submission_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_eval_audit_job
    ON ai_evaluation_audit_logs (job_id);

CREATE TABLE IF NOT EXISTS guardian_profiles (
    guardian_user_id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    phone_masked TEXT,
    preferred_language TEXT NOT NULL DEFAULT 'en' CHECK (preferred_language IN ('en', 'ne')),
    account_status TEXT NOT NULL DEFAULT 'pending' CHECK (account_status IN ('pending', 'verified', 'rejected', 'suspended')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_guardian_profiles_status
    ON guardian_profiles (account_status);

CREATE TABLE IF NOT EXISTS guardian_student_relationships (
    relationship_id TEXT PRIMARY KEY,
    guardian_user_id TEXT NOT NULL REFERENCES guardian_profiles(guardian_user_id) ON DELETE CASCADE,
    student_profile_id TEXT NOT NULL REFERENCES student_profiles(profile_id) ON DELETE RESTRICT,
    relationship_label TEXT NOT NULL DEFAULT 'Parent',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'verified', 'rejected', 'suspended')),
    requested_at TEXT NOT NULL,
    reviewed_by_admin_id TEXT,
    reviewed_at TEXT,
    review_note TEXT NOT NULL DEFAULT '',
    UNIQUE (guardian_user_id, student_profile_id)
);

CREATE INDEX IF NOT EXISTS idx_gsr_guardian_status
    ON guardian_student_relationships (guardian_user_id, status);
CREATE INDEX IF NOT EXISTS idx_gsr_student_status
    ON guardian_student_relationships (student_profile_id, status);

CREATE TABLE IF NOT EXISTS guardian_verification_requests (
    request_id TEXT PRIMARY KEY,
    guardian_user_id TEXT NOT NULL REFERENCES guardian_profiles(guardian_user_id) ON DELETE CASCADE,
    student_profile_id TEXT REFERENCES student_profiles(profile_id) ON DELETE SET NULL,
    student_identifier_input TEXT NOT NULL,
    student_name_input TEXT NOT NULL,
    relationship_label TEXT NOT NULL DEFAULT 'Parent',
    verification_note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'verified', 'rejected', 'suspended')),
    created_at TEXT NOT NULL,
    reviewed_by_admin_id TEXT,
    reviewed_at TEXT,
    admin_decision_note TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_gvr_guardian_created
    ON guardian_verification_requests (guardian_user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_gvr_status_created
    ON guardian_verification_requests (status, created_at);

CREATE TABLE IF NOT EXISTS school_announcements (
    announcement_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    audience TEXT NOT NULL DEFAULT 'all',
    created_by_admin_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_school_announcements_created
    ON school_announcements (created_at);

CREATE TABLE IF NOT EXISTS discussion_posts (
    post_id TEXT PRIMARY KEY,
    author_user_id TEXT NOT NULL,
    author_display_name TEXT NOT NULL,
    author_role TEXT NOT NULL CHECK (author_role IN ('student', 'teacher', 'administrator')),
    classroom_id TEXT REFERENCES classrooms(classroom_id) ON DELETE SET NULL,
    assignment_id TEXT REFERENCES assignments(assignment_id) ON DELETE SET NULL,
    category TEXT NOT NULL CHECK (
        category IN (
            'Mathematics',
            'Science',
            'English',
            'Computer Science',
            'General Questions',
            'Assignment Discussion'
        )
    ),
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    is_pinned INTEGER NOT NULL DEFAULT 0 CHECK (is_pinned IN (0, 1)),
    is_hidden INTEGER NOT NULL DEFAULT 0 CHECK (is_hidden IN (0, 1)),
    hidden_by_user_id TEXT,
    hidden_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_discussion_posts_category_created
    ON discussion_posts (category, created_at);
CREATE INDEX IF NOT EXISTS idx_discussion_posts_classroom
    ON discussion_posts (classroom_id);
CREATE INDEX IF NOT EXISTS idx_discussion_posts_visible
    ON discussion_posts (is_hidden, is_pinned, created_at);

CREATE TABLE IF NOT EXISTS discussion_replies (
    reply_id TEXT PRIMARY KEY,
    post_id TEXT NOT NULL REFERENCES discussion_posts(post_id) ON DELETE CASCADE,
    author_user_id TEXT NOT NULL,
    author_display_name TEXT NOT NULL,
    author_role TEXT NOT NULL CHECK (author_role IN ('student', 'teacher', 'administrator')),
    content TEXT NOT NULL,
    is_pinned INTEGER NOT NULL DEFAULT 0 CHECK (is_pinned IN (0, 1)),
    is_hidden INTEGER NOT NULL DEFAULT 0 CHECK (is_hidden IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_discussion_replies_post_created
    ON discussion_replies (post_id, created_at);

CREATE TABLE IF NOT EXISTS discussion_reactions (
    reaction_id TEXT PRIMARY KEY,
    post_id TEXT NOT NULL REFERENCES discussion_posts(post_id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    reaction_type TEXT NOT NULL DEFAULT 'helpful',
    created_at TEXT NOT NULL,
    UNIQUE (post_id, user_id, reaction_type)
);

CREATE INDEX IF NOT EXISTS idx_discussion_reactions_post
    ON discussion_reactions (post_id);

CREATE TABLE IF NOT EXISTS discussion_reports (
    report_id TEXT PRIMARY KEY,
    post_id TEXT NOT NULL REFERENCES discussion_posts(post_id) ON DELETE CASCADE,
    reply_id TEXT REFERENCES discussion_replies(reply_id) ON DELETE CASCADE,
    reported_by_user_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'dismissed')),
    reviewed_by_user_id TEXT,
    resolution_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    reviewed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_discussion_reports_status_created
    ON discussion_reports (status, created_at);

CREATE TABLE IF NOT EXISTS discussion_user_permissions (
    user_id TEXT PRIMARY KEY,
    is_suspended INTEGER NOT NULL DEFAULT 0 CHECK (is_suspended IN (0, 1)),
    reason TEXT NOT NULL DEFAULT '',
    updated_by_admin_id TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


# ---------------------------------------------------------------------------
# Portable Row Normalization Helpers (SQLite str/int <-> PostgreSQL native)
# ---------------------------------------------------------------------------


def parse_db_datetime(value: Any) -> datetime:
    """Convert either a PostgreSQL `datetime` or SQLite ISO-8601 `str` to aware `datetime`."""
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    dt = datetime.fromisoformat(str(value))
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def parse_optional_db_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    return parse_db_datetime(value)


def parse_db_json(value: Any) -> Any:
    """Return decoded Python object from either PostgreSQL `JSONB` or SQLite JSON `TEXT`."""
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    return json.loads(str(value))


def parse_db_bool(value: Any) -> bool:
    return bool(value)


def _translate_qmark_to_pyformat(sql: str) -> str:
    """Translate `?` parameter placeholders to `%s` outside single-quoted SQL string literals."""
    out: list[str] = []
    in_single_quote = False
    i = 0
    length = len(sql)
    while i < length:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single_quote and i + 1 < length and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single_quote = not in_single_quote
        elif ch == "?" and not in_single_quote:
            out.append("%s")
        elif ch == "%" and not in_single_quote:
            out.append("%%")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class PersistenceError(Exception):
    """Base safe persistence error hiding internal database driver details."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"[{code}] {message}")


class RecordNotFoundError(PersistenceError):
    """Raised when a required record does not exist in storage."""

    def __init__(self, message: str) -> None:
        super().__init__("record_not_found", message)


class DuplicateRecordError(PersistenceError):
    """Raised when inserting a record violates a uniqueness constraint."""

    def __init__(self, message: str) -> None:
        super().__init__("duplicate_record", message)


class IntegrityConstraintError(PersistenceError):
    """Raised when a relational foreign-key or CHECK constraint fails."""

    def __init__(self, message: str) -> None:
        super().__init__("integrity_constraint_violation", message)


class DBConnectionAdapter:
    """Thin dialect-portable connection wrapper unifying sqlite3 and psycopg v3."""

    def __init__(
        self,
        raw_conn: sqlite3.Connection | psycopg.Connection[dict[str, Any]],
        backend: Literal["sqlite", "postgres"],
    ) -> None:
        self._raw = raw_conn
        self._backend = backend

    @property
    def is_postgres(self) -> bool:
        return self._backend == "postgres"

    def bool_param(self, value: bool) -> bool | int:
        """Return native `bool` for PostgreSQL `BOOLEAN` and `0`/`1` for SQLite `INTEGER`."""
        return bool(value) if self._backend == "postgres" else (1 if value else 0)

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Any:
        if self._backend == "postgres":
            pg_sql = _translate_qmark_to_pyformat(sql)
            return self._raw.execute(pg_sql, tuple(params) if params else None)
        return self._raw.execute(sql, params)


class DatabaseManager:
    """Dual-backend connection & transaction manager (SQLite default, optional PostgreSQL)."""

    def __init__(
        self,
        db_path: str | Path | None = None,
        *,
        database_url: str | None = None,
        backend: Literal["sqlite", "postgres"] = "sqlite",
        pool_min_size: int = 1,
        pool_max_size: int = 5,
        connect_timeout: float = 10.0,
    ) -> None:
        self._backend: Literal["sqlite", "postgres"] = backend
        self._pool: ConnectionPool | None = None
        self._database_url: str | None = None
        self._pool_min_size = pool_min_size
        self._pool_max_size = pool_max_size
        self._connect_timeout = connect_timeout
        self._db_path: Path | None = None

        if backend == "postgres":
            cleaned_url = (database_url or "").strip()
            if not cleaned_url:
                raise ValueError("database_url is required when backend='postgres'.")
            self._database_url = cleaned_url
        else:
            raw = str(db_path if db_path is not None else "").strip()
            if not raw:
                raise ValueError("db_path must be a non-empty path.")
            if raw == ":memory:":
                raise ValueError(
                    "Use a file path (e.g., pytest tmp_path) so persistence works across connections."
                )
            path = Path(raw)
            if not path.is_absolute():
                path = BACKEND_ROOT / path
            self._db_path = path

    @classmethod
    def from_settings(cls, app_settings: Settings) -> "DatabaseManager":
        """Construct a DatabaseManager using centralized application settings."""
        if (
            app_settings.resolved_database_backend == "postgres"
            and app_settings.DATABASE_URL is not None
        ):
            return cls(
                database_url=app_settings.DATABASE_URL.get_secret_value(),
                backend="postgres",
                pool_min_size=app_settings.DB_POOL_MIN_SIZE,
                pool_max_size=app_settings.DB_POOL_MAX_SIZE,
                connect_timeout=app_settings.DB_CONNECT_TIMEOUT_SECONDS,
            )
        return cls(app_settings.SQLITE_DB_PATH, backend="sqlite")

    @property
    def backend_name(self) -> Literal["sqlite", "postgres"]:
        return self._backend

    @property
    def is_postgres(self) -> bool:
        return self._backend == "postgres"

    @property
    def db_path(self) -> Path:
        if self._db_path is None:
            raise AttributeError("db_path is only available when backend='sqlite'.")
        return self._db_path

    def open(self) -> None:
        """Open the PostgreSQL connection pool (idempotent; no-op for SQLite)."""
        if self._backend != "postgres" or self._pool is not None:
            return
        assert self._database_url is not None
        self._pool = ConnectionPool(
            conninfo=self._database_url,
            min_size=self._pool_min_size,
            max_size=self._pool_max_size,
            open=True,
            timeout=self._connect_timeout,
            kwargs={
                "row_factory": dict_row,
                "prepare_threshold": None,  # Required for Supavisor transaction pooling (port 6543)
                "connect_timeout": max(1, int(self._connect_timeout)),
            },
        )

    def close(self) -> None:
        """Close the PostgreSQL connection pool cleanly (idempotent; no-op for SQLite)."""
        if self._pool is not None:
            self._pool.close()
            self._pool = None

    def _ensure_pool(self) -> ConnectionPool:
        if self._pool is None:
            self.open()
        assert self._pool is not None
        return self._pool

    def _open_sqlite_connection(self) -> sqlite3.Connection:
        assert self._db_path is not None
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            str(self._db_path),
            timeout=10.0,
            isolation_level=None,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    @staticmethod
    def _map_postgres_error(exc: psycopg.Error, *, is_write: bool) -> PersistenceError:
        sqlstate = getattr(exc, "sqlstate", None)
        if sqlstate == "23505" or isinstance(exc, psycopg.errors.UniqueViolation):
            return DuplicateRecordError("Operation violates a uniqueness constraint.")
        if sqlstate in ("23503", "23514", "23502", "23P01") or isinstance(
            exc, psycopg.IntegrityError
        ):
            return IntegrityConstraintError(
                "Operation violates a database integrity constraint."
            )
        if is_write:
            return PersistenceError(
                "database_write_error",
                "Failed to commit changes to the persistence store.",
            )
        return PersistenceError(
            "database_read_error",
            "Failed to read from the persistence store.",
        )

    @contextmanager
    def read_connection(self) -> Iterator[DBConnectionAdapter]:
        """Provide a bounded read connection that always closes/returns cleanly."""
        if self._backend == "postgres":
            try:
                pool = self._ensure_pool()
                with pool.connection() as raw_conn:
                    yield DBConnectionAdapter(raw_conn, "postgres")
            except PersistenceError:
                raise
            except psycopg.Error as exc:
                raise self._map_postgres_error(exc, is_write=False) from exc
            return

        conn = self._open_sqlite_connection()
        try:
            yield DBConnectionAdapter(conn, "sqlite")
        except sqlite3.Error as exc:
            raise PersistenceError(
                "database_read_error",
                "Failed to read from the persistence store.",
            ) from exc
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[DBConnectionAdapter]:
        """Execute multi-statement writes atomically with automatic rollback on failure."""
        if self._backend == "postgres":
            try:
                pool = self._ensure_pool()
                with pool.connection() as raw_conn:
                    with raw_conn.transaction():
                        yield DBConnectionAdapter(raw_conn, "postgres")
            except PersistenceError:
                raise
            except psycopg.Error as exc:
                raise self._map_postgres_error(exc, is_write=True) from exc
            return

        conn = self._open_sqlite_connection()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            yield DBConnectionAdapter(conn, "sqlite")
            conn.execute("COMMIT;")
        except sqlite3.IntegrityError as exc:
            self._safe_rollback(conn)
            msg = str(exc).lower()
            if "unique" in msg or "primary key" in msg:
                raise DuplicateRecordError(
                    "Operation violates a uniqueness constraint."
                ) from exc
            raise IntegrityConstraintError(
                "Operation violates a database integrity constraint."
            ) from exc
        except sqlite3.Error as exc:
            self._safe_rollback(conn)
            raise PersistenceError(
                "database_write_error",
                "Failed to commit changes to the persistence store.",
            ) from exc
        except Exception:
            self._safe_rollback(conn)
            raise
        finally:
            conn.close()

    @staticmethod
    def _safe_rollback(conn: sqlite3.Connection) -> None:
        try:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
        except sqlite3.Error:
            pass

    def check_health(self) -> dict[str, Any]:
        """Execute a lightweight connectivity probe without leaking any credentials."""
        pool_info: dict[str, int] | None = None
        try:
            with self.read_connection() as conn:
                row = conn.execute("SELECT 1 AS ok").fetchone()
                connected = bool(row is not None and row["ok"] == 1)
            if self._backend == "postgres" and self._pool is not None:
                stats = self._pool.get_stats()
                pool_info = {
                    "min_size": self._pool_min_size,
                    "max_size": self._pool_max_size,
                    "pool_size": int(stats.get("pool_size", 0)),
                    "pool_available": int(stats.get("pool_available", 0)),
                }
            return {
                "backend": self._backend,
                "connected": connected,
                "pool": pool_info,
            }
        except Exception:
            return {
                "backend": self._backend,
                "connected": False,
                "pool": pool_info,
            }

    def initialize_schema(self) -> None:
        """Idempotently initialize SQLite schema; for PostgreSQL, verify schema connectivity."""
        if self._backend == "postgres":
            # PostgreSQL schema is managed by versioned migrations in supabase/migrations/
            self.open()
            return

        with self.transaction() as conn:
            for statement in SCHEMA_SQL.split(";"):
                cleaned = statement.strip()
                if cleaned:
                    conn.execute(cleaned)
            # Safe idempotent migration for existing hackathon SQLite files
            assign_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(assignments)").fetchall()
            }
            for col_name, col_ddl in (
                ("source_document_ref", "TEXT"),
                ("classroom_id", "TEXT"),
                ("published_at", "TEXT"),
                ("due_timezone", "TEXT NOT NULL DEFAULT 'Asia/Kathmandu'"),
                ("allow_late_submissions", "INTEGER NOT NULL DEFAULT 0"),
                ("subject", "TEXT NOT NULL DEFAULT 'Mathematics'"),
                ("topic", "TEXT NOT NULL DEFAULT ''"),
                ("assessment_instructions", "TEXT NOT NULL DEFAULT ''"),
                ("academic_year", "TEXT NOT NULL DEFAULT '2026-2027'"),
                ("allow_resubmission", "INTEGER NOT NULL DEFAULT 0"),
            ):
                if col_name not in assign_cols:
                    conn.execute(f"ALTER TABLE assignments ADD COLUMN {col_name} {col_ddl}")

            sub_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(submissions)").fetchall()
            }
            for col_name, col_ddl in (
                ("is_late", "INTEGER NOT NULL DEFAULT 0"),
                ("analysis_evidence_json", "TEXT"),
                ("classroom_id", "TEXT"),
                ("academic_year", "TEXT NOT NULL DEFAULT '2026-2027'"),
                ("version_number", "INTEGER NOT NULL DEFAULT 1"),
                ("previous_versions_json", "TEXT NOT NULL DEFAULT '[]'"),
            ):
                if col_name not in sub_cols:
                    conn.execute(f"ALTER TABLE submissions ADD COLUMN {col_name} {col_ddl}")

            sp_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(student_profiles)").fetchall()
            }
            for col_name, col_ddl in (
                ("public_student_id", "TEXT"),
                ("full_name", "TEXT"),
                ("email", "TEXT"),
                ("roll_number", "TEXT"),
                ("academic_level", "TEXT"),
                ("class_name", "TEXT"),
                ("section", "TEXT"),
                ("academic_year", "TEXT NOT NULL DEFAULT '2026-2027'"),
                ("institution", "TEXT NOT NULL DEFAULT 'Classora Academy'"),
                ("admission_number", "TEXT"),
                ("photo_url", "TEXT"),
                ("photo_storage_ref", "TEXT"),
                ("guardian_verification_status", "TEXT"),
                ("updated_at", "TEXT"),
            ):
                if col_name not in sp_cols:
                    conn.execute(f"ALTER TABLE student_profiles ADD COLUMN {col_name} {col_ddl}")
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_student_profiles_public_student_id "
                "ON student_profiles (public_student_id) WHERE public_student_id IS NOT NULL"
            )

            mem_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(classroom_memberships)").fetchall()
            }
            if "enrolled_by_teacher_id" not in mem_cols:
                conn.execute(
                    "ALTER TABLE classroom_memberships ADD COLUMN enrolled_by_teacher_id TEXT"
                )

            grd_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(student_guardian_links)").fetchall()
            }
            for col_name, col_ddl in (
                ("whatsapp_phone_e164", "TEXT"),
                ("is_whatsapp_verified", "INTEGER NOT NULL DEFAULT 0"),
                ("whatsapp_consent_granted", "INTEGER NOT NULL DEFAULT 0"),
                ("whatsapp_consent_timestamp", "TEXT"),
                ("whatsapp_consent_withdrawn_at", "TEXT"),
                ("pending_whatsapp_phone_e164", "TEXT"),
                ("whatsapp_verification_code_hash", "TEXT"),
                ("whatsapp_verification_expires_at", "TEXT"),
                ("notify_email", "INTEGER NOT NULL DEFAULT 1"),
                ("notify_whatsapp", "INTEGER NOT NULL DEFAULT 1"),
                ("notify_assignment_published", "INTEGER NOT NULL DEFAULT 1"),
                ("notify_deadline_reminders", "INTEGER NOT NULL DEFAULT 1"),
                ("notify_deadline_changes", "INTEGER NOT NULL DEFAULT 1"),
            ):
                if col_name not in grd_cols:
                    conn.execute(
                        f"ALTER TABLE student_guardian_links ADD COLUMN {col_name} {col_ddl}"
                    )

            gver_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(guardian_email_verifications)").fetchall()
            }
            for col_name, col_ddl in (
                ("guardian_whatsapp_e164", "TEXT"),
                ("whatsapp_consent_granted", "INTEGER NOT NULL DEFAULT 0"),
                ("whatsapp_consent_timestamp", "TEXT"),
            ):
                if col_name not in gver_cols:
                    conn.execute(
                        f"ALTER TABLE guardian_email_verifications ADD COLUMN {col_name} {col_ddl}"
                    )

            rev_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(teacher_reviews)").fetchall()
            }
            if "structured_feedback_json" not in rev_cols:
                conn.execute("ALTER TABLE teacher_reviews ADD COLUMN structured_feedback_json TEXT")
