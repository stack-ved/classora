-- Classora — Automatic Missing-Assignment Guardian Email Reminders
-- Local migration only (DO NOT apply to hosted Supabase without explicit user approval).

CREATE TABLE IF NOT EXISTS public.assignment_reminders (
    reminder_id TEXT PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    assignment_id TEXT NOT NULL REFERENCES public.assignments(assignment_id) ON DELETE RESTRICT,
    student_profile_id TEXT NOT NULL REFERENCES public.student_profiles(profile_id) ON DELETE RESTRICT,
    student_actor_id TEXT NOT NULL,
    guardian_link_id TEXT REFERENCES public.student_guardian_links(link_id) ON DELETE SET NULL,
    reminder_type TEXT NOT NULL CHECK (reminder_type IN ('before_deadline', 'after_deadline')),
    scheduled_for TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('pending', 'processing', 'sent', 'failed', 'skipped', 'cancelled')
    ),
    is_excused BOOLEAN NOT NULL DEFAULT FALSE,
    recipient_masked TEXT,
    provider_name TEXT,
    failure_reason TEXT,
    is_permanent_failure BOOLEAN NOT NULL DEFAULT FALSE,
    retry_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    sent_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_assignment_reminders_due
    ON public.assignment_reminders (status, scheduled_for);
CREATE INDEX IF NOT EXISTS idx_assignment_reminders_assignment
    ON public.assignment_reminders (assignment_id);
CREATE INDEX IF NOT EXISTS idx_assignment_reminders_student
    ON public.assignment_reminders (student_profile_id);

ALTER TABLE public.assignment_reminders ENABLE ROW LEVEL SECURITY;
