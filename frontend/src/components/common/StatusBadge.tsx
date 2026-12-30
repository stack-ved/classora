import React from 'react';
import { useTranslation } from 'react-i18next';
import { Badge } from '../ui';
import type { AssignmentStatus, SubmissionStatus } from '../../types/api';

type BadgeVariant = 'default' | 'neutral' | 'success' | 'warning' | 'error';

const ASSIGNMENT_VARIANT_MAP: Record<AssignmentStatus, BadgeVariant> = {
  draft: 'neutral',
  open: 'success',
  closed: 'warning',
  archived: 'neutral',
};

const SUBMISSION_VARIANT_MAP: Record<SubmissionStatus, BadgeVariant> = {
  submitted: 'neutral',
  processing: 'default',
  ready_for_teacher_review: 'default',
  needs_manual_transcription: 'warning',
  evaluation_unavailable: 'warning',
  review_in_progress: 'default',
  reviewed: 'warning',
  released: 'success',
};

export function AssignmentStatusBadge({
  status,
}: {
  status: AssignmentStatus;
}): React.ReactElement {
  const { t } = useTranslation();
  return <Badge variant={ASSIGNMENT_VARIANT_MAP[status]}>{t(`status.${status}`)}</Badge>;
}

export function SubmissionStatusBadge({
  status,
}: {
  status: SubmissionStatus;
}): React.ReactElement {
  const { t } = useTranslation();
  return <Badge variant={SUBMISSION_VARIANT_MAP[status]}>{t(`status.${status}`)}</Badge>;
}
