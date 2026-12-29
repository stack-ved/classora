-- Migration: 20261229000004_classroom_portfolio_practicals_reports.sql
-- Purpose: Extend assignments, student_profiles, and submissions for school-ready
--          identity, class isolation, versioning, digital student portfolios,
--          practical examination mark management, guardian reporting, and audit logs.
-- Compatibility: PostgreSQL 17 (Supabase nyayamath-ai). Non-destructive, idempotent.

-- 1. Extend assignments
ALTER TABLE public.assignments
    ADD COLUMN IF NOT EXISTS subject TEXT NOT NULL DEFAULT 'Mathematics',
    ADD COLUMN IF NOT EXISTS topic TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS assessment_instructions TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS academic_year TEXT NOT NULL DEFAULT '2026-2027',
    ADD COLUMN IF NOT EXISTS allow_resubmission BOOLEAN NOT NULL DEFAULT FALSE;

-- 2. Extend student_profiles (mandatory identity fields + uniqueness per institution/year/class/section)
ALTER TABLE public.student_profiles
    ADD COLUMN IF NOT EXISTS full_name TEXT,
    ADD COLUMN IF NOT EXISTS roll_number TEXT,
    ADD COLUMN IF NOT EXISTS class_name TEXT,
    ADD COLUMN IF NOT EXISTS section TEXT,
    ADD COLUMN IF NOT EXISTS academic_year TEXT NOT NULL DEFAULT '2026-2027',
    ADD COLUMN IF NOT EXISTS institution TEXT NOT NULL DEFAULT 'Classora Academy',
    ADD COLUMN IF NOT EXISTS admission_number TEXT,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

CREATE UNIQUE INDEX IF NOT EXISTS uq_student_profiles_roll_scope
    ON public.student_profiles (institution, academic_year, class_name, COALESCE(section, ''), LOWER(roll_number))
    WHERE roll_number IS NOT NULL AND class_name IS NOT NULL;

-- 3. Extend submissions (class, academic year, version history)
ALTER TABLE public.submissions
    ADD COLUMN IF NOT EXISTS classroom_id TEXT,
    ADD COLUMN IF NOT EXISTS academic_year TEXT NOT NULL DEFAULT '2026-2027',
    ADD COLUMN IF NOT EXISTS version_number INTEGER NOT NULL DEFAULT 1 CHECK (version_number >= 1),
    ADD COLUMN IF NOT EXISTS previous_versions_json JSONB NOT NULL DEFAULT '[]'::jsonb;

-- 4. Practical examination assessments
CREATE TABLE IF NOT EXISTS public.practical_assessments (
    practical_id TEXT PRIMARY KEY,
    classroom_id TEXT NOT NULL REFERENCES public.classrooms(classroom_id) ON DELETE RESTRICT,
    teacher_id TEXT NOT NULL,
    title TEXT NOT NULL,
    subject TEXT NOT NULL,
    academic_year TEXT NOT NULL DEFAULT '2026-2027',
    exam_date TEXT NOT NULL,
    criteria_json JSONB NOT NULL,
    total_max_marks DOUBLE PRECISION NOT NULL CHECK (total_max_marks > 0),
    status TEXT NOT NULL CHECK (status IN ('draft', 'open', 'completed')),
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_practical_assessments_classroom_id
    ON public.practical_assessments (classroom_id);
CREATE INDEX IF NOT EXISTS idx_practical_assessments_teacher_id
    ON public.practical_assessments (teacher_id);

-- 5. Practical examination marks
CREATE TABLE IF NOT EXISTS public.practical_marks (
    mark_id TEXT PRIMARY KEY,
    practical_id TEXT NOT NULL REFERENCES public.practical_assessments(practical_id) ON DELETE RESTRICT,
    classroom_id TEXT NOT NULL REFERENCES public.classrooms(classroom_id) ON DELETE RESTRICT,
    student_profile_id TEXT NOT NULL REFERENCES public.student_profiles(profile_id) ON DELETE RESTRICT,
    student_actor_id TEXT NOT NULL,
    academic_year TEXT NOT NULL DEFAULT '2026-2027',
    criterion_marks_json JSONB NOT NULL,
    total_marks DOUBLE PRECISION CHECK (total_marks IS NULL OR total_marks >= 0),
    max_marks DOUBLE PRECISION NOT NULL CHECK (max_marks > 0),
    remarks TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('draft', 'approved')),
    teacher_id TEXT NOT NULL,
    approved_by TEXT,
    approved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    UNIQUE (practical_id, student_profile_id)
);

CREATE INDEX IF NOT EXISTS idx_practical_marks_student_profile_id
    ON public.practical_marks (student_profile_id);
CREATE INDEX IF NOT EXISTS idx_practical_marks_practical_id
    ON public.practical_marks (practical_id);

-- 6. Verified student-guardian links
CREATE TABLE IF NOT EXISTS public.student_guardian_links (
    link_id TEXT PRIMARY KEY,
    student_profile_id TEXT NOT NULL REFERENCES public.student_profiles(profile_id) ON DELETE RESTRICT,
    guardian_name TEXT NOT NULL,
    guardian_email TEXT NOT NULL,
    relationship TEXT NOT NULL DEFAULT 'Guardian',
    guardian_actor_id TEXT,
    is_verified BOOLEAN NOT NULL DEFAULT TRUE,
    linked_by_teacher_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    UNIQUE (student_profile_id, guardian_email)
);

CREATE INDEX IF NOT EXISTS idx_guardian_links_student_profile_id
    ON public.student_guardian_links (student_profile_id);

-- 7. Generated academic progress reports
CREATE TABLE IF NOT EXISTS public.academic_reports (
    report_id TEXT PRIMARY KEY,
    student_profile_id TEXT NOT NULL REFERENCES public.student_profiles(profile_id) ON DELETE RESTRICT,
    student_actor_id TEXT NOT NULL,
    classroom_id TEXT,
    academic_year TEXT NOT NULL,
    generated_by_teacher_id TEXT NOT NULL,
    teacher_remarks TEXT NOT NULL DEFAULT '',
    report_snapshot_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_academic_reports_student_profile_id
    ON public.academic_reports (student_profile_id);

-- 8. Controlled, revocable, time-limited guardian report shares
CREATE TABLE IF NOT EXISTS public.report_shares (
    share_id TEXT PRIMARY KEY,
    report_id TEXT NOT NULL REFERENCES public.academic_reports(report_id) ON DELETE RESTRICT,
    guardian_link_id TEXT NOT NULL REFERENCES public.student_guardian_links(link_id) ON DELETE RESTRICT,
    share_token TEXT NOT NULL UNIQUE,
    shared_by_teacher_id TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    access_count INTEGER NOT NULL DEFAULT 0,
    last_accessed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_report_shares_report_id
    ON public.report_shares (report_id);

-- 9. Academic record audit log
CREATE TABLE IF NOT EXISTS public.academic_record_audit_logs (
    audit_id TEXT PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    student_profile_id TEXT,
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    previous_value_json JSONB,
    new_value_json JSONB,
    reason TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_entity
    ON public.academic_record_audit_logs (entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_student
    ON public.academic_record_audit_logs (student_profile_id);

-- 10. Default-deny Row Level Security on all new tables (accessed via FastAPI server only)
ALTER TABLE public.practical_assessments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.practical_marks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.student_guardian_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.academic_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.report_shares ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.academic_record_audit_logs ENABLE ROW LEVEL SECURITY;
