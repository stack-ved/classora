-- Migration: 20261229000007_teacher_daily_desk.sql
-- Purpose: Add Phase 1 Teacher Daily Desk tables (timetable, classroom attendance,
--          lesson progress, private teacher notes, follow-up actions, and explainable
--          student attention acknowledgements).
-- Compatibility: PostgreSQL 17 (Supabase nyayamath-ai). Non-destructive, idempotent.

CREATE TABLE IF NOT EXISTS public.teacher_timetable_entries (
    entry_id TEXT PRIMARY KEY,
    teacher_id TEXT NOT NULL,
    classroom_id TEXT NOT NULL REFERENCES public.classrooms(classroom_id) ON DELETE RESTRICT,
    subject TEXT NOT NULL,
    grade_level TEXT NOT NULL,
    day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 0 AND 6),
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    room TEXT NOT NULL DEFAULT '',
    lesson_topic TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled', 'completed', 'cancelled')),
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_timetable_teacher_day
    ON public.teacher_timetable_entries (teacher_id, day_of_week, start_time);

CREATE TABLE IF NOT EXISTS public.classroom_attendance_sessions (
    session_id TEXT PRIMARY KEY,
    classroom_id TEXT NOT NULL REFERENCES public.classrooms(classroom_id) ON DELETE RESTRICT,
    teacher_id TEXT NOT NULL,
    attendance_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed' CHECK (status IN ('draft', 'completed')),
    created_by TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    UNIQUE (classroom_id, attendance_date)
);

CREATE INDEX IF NOT EXISTS idx_attendance_sessions_teacher_date
    ON public.classroom_attendance_sessions (teacher_id, attendance_date);

CREATE TABLE IF NOT EXISTS public.classroom_attendance_records (
    record_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES public.classroom_attendance_sessions(session_id) ON DELETE CASCADE,
    classroom_id TEXT NOT NULL REFERENCES public.classrooms(classroom_id) ON DELETE RESTRICT,
    student_profile_id TEXT NOT NULL REFERENCES public.student_profiles(profile_id) ON DELETE RESTRICT,
    attendance_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('present', 'absent', 'late')),
    note TEXT NOT NULL DEFAULT '',
    recorded_by TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    UNIQUE (classroom_id, student_profile_id, attendance_date)
);

CREATE INDEX IF NOT EXISTS idx_attendance_records_class_date
    ON public.classroom_attendance_records (classroom_id, attendance_date);
CREATE INDEX IF NOT EXISTS idx_attendance_records_student
    ON public.classroom_attendance_records (student_profile_id, attendance_date);

CREATE TABLE IF NOT EXISTS public.lesson_progress_records (
    lesson_id TEXT PRIMARY KEY,
    classroom_id TEXT NOT NULL REFERENCES public.classrooms(classroom_id) ON DELETE RESTRICT,
    teacher_id TEXT NOT NULL,
    subject TEXT NOT NULL,
    topic TEXT NOT NULL,
    learning_objective TEXT NOT NULL DEFAULT '',
    planned_date TEXT NOT NULL,
    completed_date TEXT,
    status TEXT NOT NULL DEFAULT 'not_started' CHECK (status IN ('not_started', 'in_progress', 'completed')),
    teacher_notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lesson_progress_teacher_class
    ON public.lesson_progress_records (teacher_id, classroom_id, planned_date);

CREATE TABLE IF NOT EXISTS public.teacher_daily_notes (
    note_id TEXT PRIMARY KEY,
    teacher_id TEXT NOT NULL,
    classroom_id TEXT REFERENCES public.classrooms(classroom_id) ON DELETE RESTRICT,
    student_profile_id TEXT REFERENCES public.student_profiles(profile_id) ON DELETE RESTRICT,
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
    is_private BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_teacher_notes_teacher_date
    ON public.teacher_daily_notes (teacher_id, note_date);

CREATE TABLE IF NOT EXISTS public.teacher_follow_ups (
    followup_id TEXT PRIMARY KEY,
    teacher_id TEXT NOT NULL,
    classroom_id TEXT REFERENCES public.classrooms(classroom_id) ON DELETE RESTRICT,
    student_profile_id TEXT REFERENCES public.student_profiles(profile_id) ON DELETE RESTRICT,
    signal_key TEXT,
    title TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    due_date TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'completed', 'dismissed')),
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_teacher_followups_teacher_status
    ON public.teacher_follow_ups (teacher_id, status, due_date);

CREATE TABLE IF NOT EXISTS public.student_attention_acknowledgements (
    ack_id TEXT PRIMARY KEY,
    teacher_id TEXT NOT NULL,
    student_profile_id TEXT NOT NULL REFERENCES public.student_profiles(profile_id) ON DELETE RESTRICT,
    classroom_id TEXT NOT NULL REFERENCES public.classrooms(classroom_id) ON DELETE RESTRICT,
    signal_key TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('acknowledged', 'dismissed', 'followup_created')),
    note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    UNIQUE (teacher_id, signal_key)
);

CREATE INDEX IF NOT EXISTS idx_attention_ack_teacher
    ON public.student_attention_acknowledgements (teacher_id, signal_key);

-- Default-deny Row Level Security on all new Teacher Daily Desk tables
ALTER TABLE public.teacher_timetable_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.classroom_attendance_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.classroom_attendance_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.lesson_progress_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.teacher_daily_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.teacher_follow_ups ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.student_attention_acknowledgements ENABLE ROW LEVEL SECURITY;
