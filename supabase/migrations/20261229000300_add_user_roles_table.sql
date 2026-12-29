-- NyayaMath AI — Migration 0003: Server-controlled user_roles table (default-deny RLS)
-- Stores authoritative server-side roles ('student', 'teacher', 'administrator').
-- Never trusts browser-editable Supabase user_metadata for authorization.

CREATE TABLE IF NOT EXISTS public.user_roles (
    user_id TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('student', 'teacher', 'administrator')),
    assigned_by TEXT NOT NULL,
    assigned_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_user_roles_role
    ON public.user_roles (role);

ALTER TABLE public.user_roles ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.user_roles FROM anon, authenticated;
