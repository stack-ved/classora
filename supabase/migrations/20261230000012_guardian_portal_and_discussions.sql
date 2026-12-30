-- Classora — Migration 0012: Guardian Portal Role, Secure Linking & Student Discussions
-- Follows Supabase Postgres best practices: indexed FKs, explicit CHECK constraints,
-- default-deny RLS on every table (server-side FastAPI RBAC is authoritative).

-- 1. Extend server-controlled user_roles to support 'guardian'
ALTER TABLE public.user_roles
    DROP CONSTRAINT IF EXISTS user_roles_role_check;

ALTER TABLE public.user_roles
    ADD CONSTRAINT user_roles_role_check
    CHECK (role IN ('student', 'teacher', 'guardian', 'administrator'));

-- 2. Guardian Profiles (1 per authenticated guardian user)
CREATE TABLE IF NOT EXISTS public.guardian_profiles (
    guardian_user_id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    phone_masked TEXT,
    preferred_language TEXT NOT NULL DEFAULT 'en' CHECK (preferred_language IN ('en', 'ne')),
    account_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (account_status IN ('pending', 'verified', 'rejected', 'suspended')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_guardian_profiles_status
    ON public.guardian_profiles (account_status);

-- 3. Guardian <-> Student Relationships (many-to-many; requires admin verification)
CREATE TABLE IF NOT EXISTS public.guardian_student_relationships (
    relationship_id TEXT PRIMARY KEY,
    guardian_user_id TEXT NOT NULL REFERENCES public.guardian_profiles(guardian_user_id) ON DELETE CASCADE,
    student_profile_id TEXT NOT NULL REFERENCES public.student_profiles(profile_id) ON DELETE RESTRICT,
    relationship_label TEXT NOT NULL DEFAULT 'Parent',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'verified', 'rejected', 'suspended')),
    requested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reviewed_by_admin_id TEXT,
    reviewed_at TIMESTAMPTZ,
    review_note TEXT NOT NULL DEFAULT '',
    UNIQUE (guardian_user_id, student_profile_id)
);

CREATE INDEX IF NOT EXISTS idx_gsr_guardian_status
    ON public.guardian_student_relationships (guardian_user_id, status);
CREATE INDEX IF NOT EXISTS idx_gsr_student_status
    ON public.guardian_student_relationships (student_profile_id, status);

-- 4. Guardian Verification & Student Linking Requests (audit trail + admin approval queue)
CREATE TABLE IF NOT EXISTS public.guardian_verification_requests (
    request_id TEXT PRIMARY KEY,
    guardian_user_id TEXT NOT NULL REFERENCES public.guardian_profiles(guardian_user_id) ON DELETE CASCADE,
    student_profile_id TEXT REFERENCES public.student_profiles(profile_id) ON DELETE SET NULL,
    student_identifier_input TEXT NOT NULL,
    student_name_input TEXT NOT NULL,
    relationship_label TEXT NOT NULL DEFAULT 'Parent',
    verification_note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'verified', 'rejected', 'suspended')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reviewed_by_admin_id TEXT,
    reviewed_at TIMESTAMPTZ,
    admin_decision_note TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_gvr_guardian_created
    ON public.guardian_verification_requests (guardian_user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_gvr_status_created
    ON public.guardian_verification_requests (status, created_at DESC);

-- 5. School Announcements (Admin -> Guardians & Students)
CREATE TABLE IF NOT EXISTS public.school_announcements (
    announcement_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    audience TEXT NOT NULL DEFAULT 'all',
    created_by_admin_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_school_announcements_created
    ON public.school_announcements (created_at DESC);

-- 6. Student Discussion Posts
CREATE TABLE IF NOT EXISTS public.discussion_posts (
    post_id TEXT PRIMARY KEY,
    author_user_id TEXT NOT NULL,
    author_display_name TEXT NOT NULL,
    author_role TEXT NOT NULL CHECK (author_role IN ('student', 'teacher', 'administrator')),
    classroom_id TEXT REFERENCES public.classrooms(classroom_id) ON DELETE SET NULL,
    assignment_id TEXT REFERENCES public.assignments(assignment_id) ON DELETE SET NULL,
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
    is_pinned BOOLEAN NOT NULL DEFAULT FALSE,
    is_hidden BOOLEAN NOT NULL DEFAULT FALSE,
    hidden_by_user_id TEXT,
    hidden_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_discussion_posts_category_created
    ON public.discussion_posts (category, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_discussion_posts_classroom
    ON public.discussion_posts (classroom_id) WHERE classroom_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_discussion_posts_assignment
    ON public.discussion_posts (assignment_id) WHERE assignment_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_discussion_posts_visible
    ON public.discussion_posts (is_hidden, is_pinned DESC, created_at DESC);

-- 7. Discussion Replies
CREATE TABLE IF NOT EXISTS public.discussion_replies (
    reply_id TEXT PRIMARY KEY,
    post_id TEXT NOT NULL REFERENCES public.discussion_posts(post_id) ON DELETE CASCADE,
    author_user_id TEXT NOT NULL,
    author_display_name TEXT NOT NULL,
    author_role TEXT NOT NULL CHECK (author_role IN ('student', 'teacher', 'administrator')),
    content TEXT NOT NULL,
    is_pinned BOOLEAN NOT NULL DEFAULT FALSE,
    is_hidden BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_discussion_replies_post_created
    ON public.discussion_replies (post_id, created_at ASC);

-- 8. Discussion Reactions (1 reaction per user per post per type)
CREATE TABLE IF NOT EXISTS public.discussion_reactions (
    reaction_id TEXT PRIMARY KEY,
    post_id TEXT NOT NULL REFERENCES public.discussion_posts(post_id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    reaction_type TEXT NOT NULL DEFAULT 'helpful',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (post_id, user_id, reaction_type)
);

CREATE INDEX IF NOT EXISTS idx_discussion_reactions_post
    ON public.discussion_reactions (post_id);

-- 9. Discussion Content Reports (Teacher & Admin moderation queue)
CREATE TABLE IF NOT EXISTS public.discussion_reports (
    report_id TEXT PRIMARY KEY,
    post_id TEXT NOT NULL REFERENCES public.discussion_posts(post_id) ON DELETE CASCADE,
    reply_id TEXT REFERENCES public.discussion_replies(reply_id) ON DELETE CASCADE,
    reported_by_user_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'dismissed')),
    reviewed_by_user_id TEXT,
    resolution_note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reviewed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_discussion_reports_status_created
    ON public.discussion_reports (status, created_at DESC);

-- 10. Discussion User Permissions (Admin can suspend inappropriate discussion access)
CREATE TABLE IF NOT EXISTS public.discussion_user_permissions (
    user_id TEXT PRIMARY KEY,
    is_suspended BOOLEAN NOT NULL DEFAULT FALSE,
    reason TEXT NOT NULL DEFAULT '',
    updated_by_admin_id TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 11. Default-Deny Row Level Security (Zero direct browser PostgREST exposure)
ALTER TABLE public.guardian_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.guardian_student_relationships ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.guardian_verification_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.school_announcements ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.discussion_posts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.discussion_replies ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.discussion_reactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.discussion_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.discussion_user_permissions ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.guardian_profiles FROM anon, authenticated;
REVOKE ALL ON TABLE public.guardian_student_relationships FROM anon, authenticated;
REVOKE ALL ON TABLE public.guardian_verification_requests FROM anon, authenticated;
REVOKE ALL ON TABLE public.school_announcements FROM anon, authenticated;
REVOKE ALL ON TABLE public.discussion_posts FROM anon, authenticated;
REVOKE ALL ON TABLE public.discussion_replies FROM anon, authenticated;
REVOKE ALL ON TABLE public.discussion_reactions FROM anon, authenticated;
REVOKE ALL ON TABLE public.discussion_reports FROM anon, authenticated;
REVOKE ALL ON TABLE public.discussion_user_permissions FROM anon, authenticated;
