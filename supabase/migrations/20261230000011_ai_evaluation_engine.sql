-- Classora — Isolated AI-Powered Assignment Evaluation & Feedback Engine
-- Local migration only (DO NOT apply to hosted Supabase without explicit user approval).

CREATE TABLE IF NOT EXISTS public.ai_evaluation_jobs (
    job_id TEXT PRIMARY KEY,
    submission_id TEXT NOT NULL REFERENCES public.submissions(submission_id) ON DELETE RESTRICT,
    assignment_id TEXT NOT NULL REFERENCES public.assignments(assignment_id) ON DELETE RESTRICT,
    student_actor_id TEXT NOT NULL,
    student_profile_id TEXT REFERENCES public.student_profiles(profile_id) ON DELETE SET NULL,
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
    extraction_json JSONB,
    error_message TEXT,
    is_permanent_failure BOOLEAN NOT NULL DEFAULT FALSE,
    retry_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL,
    UNIQUE (submission_id, attempt_number)
);

CREATE INDEX IF NOT EXISTS idx_ai_eval_jobs_status
    ON public.ai_evaluation_jobs (status, created_at);
CREATE INDEX IF NOT EXISTS idx_ai_eval_jobs_submission
    ON public.ai_evaluation_jobs (submission_id);
CREATE INDEX IF NOT EXISTS idx_ai_eval_jobs_assignment
    ON public.ai_evaluation_jobs (assignment_id);

CREATE TABLE IF NOT EXISTS public.ai_question_evaluations (
    eval_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES public.ai_evaluation_jobs(job_id) ON DELETE CASCADE,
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
    suggested_marks DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    max_marks DOUBLE PRECISION NOT NULL,
    math_verified BOOLEAN NOT NULL DEFAULT FALSE,
    math_verification_notes TEXT NOT NULL DEFAULT '',
    confidence DOUBLE PRECISION,
    mistake_diagnosis_json JSONB,
    marking_reasoning TEXT NOT NULL DEFAULT '',
    recommended_next_step TEXT NOT NULL DEFAULT '',
    is_uncertain BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_q_evals_job
    ON public.ai_question_evaluations (job_id);

CREATE TABLE IF NOT EXISTS public.ai_feedback_reports (
    report_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL UNIQUE REFERENCES public.ai_evaluation_jobs(job_id) ON DELETE CASCADE,
    submission_id TEXT NOT NULL REFERENCES public.submissions(submission_id) ON DELETE RESTRICT,
    assignment_id TEXT NOT NULL REFERENCES public.assignments(assignment_id) ON DELETE RESTRICT,
    student_actor_id TEXT NOT NULL,
    overview_json JSONB NOT NULL,
    weaknesses_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    strengths_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    improvement_plan_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.ai_teacher_reviews (
    review_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL UNIQUE REFERENCES public.ai_evaluation_jobs(job_id) ON DELETE CASCADE,
    submission_id TEXT NOT NULL REFERENCES public.submissions(submission_id) ON DELETE RESTRICT,
    teacher_id TEXT NOT NULL,
    review_status TEXT NOT NULL CHECK (
        review_status IN ('in_review', 'approved', 'rejected', 'published')
    ),
    teacher_question_overrides_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    final_total_marks DOUBLE PRECISION,
    max_total_marks DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    teacher_comments TEXT NOT NULL DEFAULT '',
    approved_at TIMESTAMPTZ,
    published_at TIMESTAMPTZ,
    guardian_notified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_teacher_reviews_submission
    ON public.ai_teacher_reviews (submission_id);

CREATE TABLE IF NOT EXISTS public.ai_evaluation_audit_logs (
    audit_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES public.ai_evaluation_jobs(job_id) ON DELETE CASCADE,
    submission_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    details_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_eval_audit_job
    ON public.ai_evaluation_audit_logs (job_id);

ALTER TABLE public.ai_evaluation_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_question_evaluations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_feedback_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_teacher_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_evaluation_audit_logs ENABLE ROW LEVEL SECURITY;
