-- Migration: 20261229000008_guardian_assignment_notifications.sql
-- Purpose: Extend student_guardian_links with WhatsApp verification & notification
--          preferences, and add guardian_notifications delivery tracking table with
--          idempotency constraints and default-deny RLS.
-- Compatibility: PostgreSQL 17 (Supabase nyayamath-ai). Non-destructive, idempotent.

ALTER TABLE public.student_guardian_links
    ADD COLUMN IF NOT EXISTS whatsapp_phone_e164 TEXT,
    ADD COLUMN IF NOT EXISTS is_whatsapp_verified BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS pending_whatsapp_phone_e164 TEXT,
    ADD COLUMN IF NOT EXISTS whatsapp_verification_code_hash TEXT,
    ADD COLUMN IF NOT EXISTS whatsapp_verification_expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS notify_email BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS notify_whatsapp BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS notify_assignment_published BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS notify_deadline_reminders BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS notify_deadline_changes BOOLEAN NOT NULL DEFAULT TRUE;

CREATE TABLE IF NOT EXISTS public.guardian_notifications (
    notification_id TEXT PRIMARY KEY,
    assignment_id TEXT NOT NULL REFERENCES public.assignments(assignment_id) ON DELETE RESTRICT,
    student_profile_id TEXT NOT NULL REFERENCES public.student_profiles(profile_id) ON DELETE RESTRICT,
    guardian_link_id TEXT NOT NULL REFERENCES public.student_guardian_links(link_id) ON DELETE RESTRICT,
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
    is_permanent_failure BOOLEAN NOT NULL DEFAULT FALSE,
    retry_count INTEGER NOT NULL DEFAULT 0 CHECK (retry_count >= 0),
    created_at TIMESTAMPTZ NOT NULL,
    sent_at TIMESTAMPTZ,
    delivered_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL,
    UNIQUE (assignment_id, guardian_link_id, channel, notification_type, event_key)
);

CREATE INDEX IF NOT EXISTS idx_guardian_notif_assignment
    ON public.guardian_notifications (assignment_id, channel, status);
CREATE INDEX IF NOT EXISTS idx_guardian_notif_provider_msg
    ON public.guardian_notifications (provider_message_id);

ALTER TABLE public.guardian_notifications ENABLE ROW LEVEL SECURITY;
