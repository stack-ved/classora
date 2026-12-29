-- Migration: 20261229000005_guardian_email_verification.sql
-- Purpose: Add mandatory guardian email verification table and student verification state.
-- Compatibility: PostgreSQL 17 (Supabase nyayamath-ai). Non-destructive, idempotent.

-- 1. Track authoritative backend-controlled guardian verification state on student_profiles
ALTER TABLE public.student_profiles
    ADD COLUMN IF NOT EXISTS guardian_verification_status TEXT
        CHECK (
            guardian_verification_status IS NULL
            OR guardian_verification_status IN (
                'pending_guardian_verification',
                'guardian_verified',
                'verification_expired',
                'verification_failed',
                'guardian_email_change_pending'
            )
        );

-- 2. Dedicated guardian email verification tokens (stores SHA-256 token_hash only; never raw tokens)
CREATE TABLE IF NOT EXISTS public.guardian_email_verifications (
    id TEXT PRIMARY KEY,
    student_user_id TEXT NOT NULL,
    student_profile_id TEXT REFERENCES public.student_profiles(profile_id) ON DELETE RESTRICT,
    guardian_name TEXT NOT NULL,
    guardian_email TEXT NOT NULL,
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
    expires_at TIMESTAMPTZ NOT NULL,
    verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_guardian_verifications_student
    ON public.guardian_email_verifications (student_user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_guardian_verifications_token_hash
    ON public.guardian_email_verifications (token_hash);
CREATE INDEX IF NOT EXISTS idx_guardian_verifications_status
    ON public.guardian_email_verifications (status);

-- 3. Default-deny Row Level Security (FastAPI backend only)
ALTER TABLE public.guardian_email_verifications ENABLE ROW LEVEL SECURITY;
