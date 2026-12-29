-- NyayaMath AI — Migration 0002: Covering index for student_notifications.classroom_id FK
-- Resolves Supabase performance advisor `0001_unindexed_foreign_keys`.

CREATE INDEX IF NOT EXISTS idx_notifications_classroom_id
    ON public.student_notifications (classroom_id);
