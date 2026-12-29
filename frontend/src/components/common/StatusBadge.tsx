import React from 'react';
import { Badge } from '../ui';
import type { AssignmentStatus, SubmissionStatus } from '../../types/api';

type BadgeVariant = 'default' | 'neutral' | 'success' | 'warning' | 'error';

const ASSIGNMENT_STATUS_MAP: Record<
  AssignmentStatus,
  { label: string; variant: BadgeVariant }
> = {
  draft: { label: 'Draft', variant: 'neutral' },
  open: { label: 'Open', variant: 'success' },
  closed: { label: 'Closed', variant: 'warning' },
  archived: { label: 'Archived', variant: 'neutral' },
};

const SUBMISSION_STATUS_MAP: Record<
  SubmissionStatus,
  { label: string; variant: BadgeVariant }
> = {
  submitted: { label: 'Submitted', variant: 'neutral' },
  processing: { label: 'Processing', variant: 'default' },
  ready_for_teacher_review: { label: 'Ready for Review', variant: 'default' },
  needs_manual_transcription: { label: 'Needs Manual Transcription', variant: 'warning' },
  evaluation_unavailable: { label: 'Manual Review Required', variant: 'warning' },
  review_in_progress: { label: 'Review in Progress', variant: 'default' },
  reviewed: { label: 'Reviewed (Unreleased)', variant: 'warning' },
  released: { label: 'Released', variant: 'success' },
};

export function AssignmentStatusBadge({
  status,
}: {
  status: AssignmentStatus;
}): React.ReactElement {
  const cfg = ASSIGNMENT_STATUS_MAP[status];
  return <Badge variant={cfg.variant}>{cfg.label}</Badge>;
}

export function SubmissionStatusBadge({
  status,
}: {
  status: SubmissionStatus;
}): React.ReactElement {
  const cfg = SUBMISSION_STATUS_MAP[status];
  return <Badge variant={cfg.variant}>{cfg.label}</Badge>;
}
