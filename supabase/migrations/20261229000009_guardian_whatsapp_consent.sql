-- Classora — Compulsory Guardian WhatsApp Number & Explicit Consent Tracking
-- Local migration only (DO NOT apply to hosted Supabase without explicit user approval).

ALTER TABLE public.student_guardian_links
    ADD COLUMN IF NOT EXISTS whatsapp_consent_granted BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS whatsapp_consent_timestamp TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS whatsapp_consent_withdrawn_at TIMESTAMPTZ;

ALTER TABLE public.guardian_email_verifications
    ADD COLUMN IF NOT EXISTS guardian_whatsapp_e164 TEXT,
    ADD COLUMN IF NOT EXISTS whatsapp_consent_granted BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS whatsapp_consent_timestamp TIMESTAMPTZ;
