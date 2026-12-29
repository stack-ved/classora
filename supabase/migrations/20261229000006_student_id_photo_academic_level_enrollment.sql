-- Migration: 20261229000006_student_id_photo_academic_level_enrollment.sql
-- Purpose: Add cryptographically random non-sequential public_student_id (CLS-XXXXXXXX),
--          academic_level, authenticated email, profile photo references, and teacher
--          direct enrollment tracking on classroom_memberships.
-- Compatibility: PostgreSQL 17 (Supabase nyayamath-ai). Non-destructive, idempotent.

ALTER TABLE public.student_profiles
    ADD COLUMN IF NOT EXISTS public_student_id TEXT,
    ADD COLUMN IF NOT EXISTS email TEXT,
    ADD COLUMN IF NOT EXISTS academic_level TEXT,
    ADD COLUMN IF NOT EXISTS photo_url TEXT,
    ADD COLUMN IF NOT EXISTS photo_storage_ref TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS uq_student_profiles_public_student_id
    ON public.student_profiles (public_student_id)
    WHERE public_student_id IS NOT NULL;

ALTER TABLE public.classroom_memberships
    ADD COLUMN IF NOT EXISTS enrolled_by_teacher_id TEXT;
