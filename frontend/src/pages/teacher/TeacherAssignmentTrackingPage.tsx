import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card } from '../../components/ui';
import { EmptyState, ErrorBanner, LoadingState } from '../../components/common/StateBanner';
import type {
  AssignmentGuardianNotificationsResponse,
  AssignmentReminderHistoryResponse,
  AssignmentTrackingResponse,
} from '../../types/api';

function formatLabel(raw: string): string {
  return raw.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

export default function TeacherAssignmentTrackingPage(): React.ReactElement | null {
  const { assignmentId } = useParams<{ assignmentId: string }>();
  const { actor } = useDemoAuth();

  const [data, setData] = useState<AssignmentTrackingResponse | null>(null);
  const [guardianNotifs, setGuardianNotifs] =
    useState<AssignmentGuardianNotificationsResponse | null>(null);
  const [reminderHistory, setReminderHistory] =
    useState<AssignmentReminderHistoryResponse | null>(null);
  const [retryingNotifs, setRetryingNotifs] = useState(false);
  const [notifFeedback, setNotifFeedback] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [timeliness, setTimeliness] = useState('');
  const [sort, setSort] = useState<'asc' | 'desc'>('desc');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadTracking = useCallback(async () => {
    if (!actor || !assignmentId) return;
    setLoading(true);
    setError(null);
    try {
      const [res, notifsRes, remRes] = await Promise.all([
        apiClient.getAssignmentTracking(actor, assignmentId, {
          q: search,
          statusFilter,
          timeliness,
          sort,
        }),
        apiClient
          .getAssignmentGuardianNotifications(actor, assignmentId)
          .catch(() => null),
        apiClient
          .listAssignmentReminderHistory(actor, assignmentId)
          .catch(() => null),
      ]);
      setData(res);
      setGuardianNotifs(notifsRes);
      setReminderHistory(remRes);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load assignment tracking.');
    } finally {
      setLoading(false);
    }
  }, [actor, assignmentId, search, statusFilter, timeliness, sort]);

  useEffect(() => {
    void loadTracking();
  }, [loadTracking]);

  const handleRetryNotifications = async () => {
    if (!actor || !assignmentId) return;
    setRetryingNotifs(true);
    setNotifFeedback(null);
    try {
      const res = await apiClient.retryAssignmentGuardianNotifications(actor, assignmentId);
      setNotifFeedback(
        `Retried ${res.retried} failed notification(s): ${res.succeeded} accepted, ${res.still_failed} still failed.`
      );
      const refreshed = await apiClient.getAssignmentGuardianNotifications(actor, assignmentId);
      setGuardianNotifs(refreshed);
    } catch (err) {
      setNotifFeedback(
        err instanceof ApiError ? err.detail : 'Failed to retry guardian notifications.'
      );
    } finally {
      setRetryingNotifs(false);
    }
  };

  if (loading && !data) return <LoadingState message="Loading assignment submission tracking..." />;
  if (error && !data) return <ErrorBanner message={error} onRetry={() => void loadTracking()} />;
  if (!data) return null;

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>Submission Tracking: {data.title}</h1>
          <p>
            {data.classroom_name ? `${data.classroom_name} • ` : ''}
            Max Marks: {data.total_max_marks} &bull;{' '}
            {data.due_at
              ? `Deadline: ${new Date(data.due_at).toLocaleString()} (${data.due_timezone})`
              : 'No deadline'}
          </p>
        </div>
        <div className="nm-actions">
          {data.classroom_id && (
            <Link to={`/teacher/classrooms/${data.classroom_id}`}>
              <Button variant="secondary" size="sm">Back to Classroom</Button>
            </Link>
          )}
          <Button variant="secondary" size="sm" onClick={() => void loadTracking()}>
            Refresh
          </Button>
        </div>
      </div>

      {error && <ErrorBanner message={error} />}

      <div className="nm-grid nm-grid--3" style={{ marginBottom: 'var(--space-6)' }}>
        <Card>
          <div className="nm-stat-label">Eligible Students</div>
          <div className="nm-stat-value">{data.eligible_students}</div>
        </Card>
        <Card>
          <div className="nm-stat-label">Submitted / Pending</div>
          <div className="nm-stat-value">
            {data.submitted_count} / {data.pending_count}
          </div>
        </Card>
        <Card>
          <div className="nm-stat-label">Late / Awaiting Review / Released</div>
          <div className="nm-stat-value">
            {data.late_count} / {data.awaiting_review_count} / {data.released_count}
          </div>
        </Card>
      </div>

      {guardianNotifs && (
        <Card
          title="Guardian Notification Status"
          subtitle="Automatic Email & WhatsApp alerts triggered when this assignment was published. Raw guardian contacts are protected."
          style={{ marginBottom: 'var(--space-6)' }}
        >
          {notifFeedback && (
            <div
              className="nm-alert nm-alert--info"
              style={{ marginBottom: 'var(--space-4)' }}
            >
              {notifFeedback}
            </div>
          )}

          {guardianNotifs.totals.total === 0 ? (
            <p className="nm-muted" style={{ margin: 0 }}>
              No guardian notifications have been queued yet (draft assignments or classrooms without verified guardians do not trigger alerts).
            </p>
          ) : (
            <>
              <div className="nm-table-wrap" style={{ marginBottom: 'var(--space-4)' }}>
                <table className="nm-table">
                  <thead>
                    <tr>
                      <th>Channel</th>
                      <th>Sent / Accepted</th>
                      <th>Delivered</th>
                      <th>Pending</th>
                      <th>Failed</th>
                      <th>Not Configured</th>
                      <th>Skipped</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(['email', 'whatsapp'] as const).map((channel) => {
                      const c = guardianNotifs.channels[channel];
                      return (
                        <tr key={channel}>
                          <td>
                            <strong>{channel === 'email' ? 'Email (Resend)' : 'WhatsApp (Cloud API)'}</strong>
                          </td>
                          <td>
                            <Badge variant={c.sent > 0 ? 'success' : 'neutral'} size="sm">
                              {c.sent}
                            </Badge>
                          </td>
                          <td>
                            <Badge variant={c.delivered > 0 ? 'success' : 'neutral'} size="sm">
                              {c.delivered}
                            </Badge>
                          </td>
                          <td>{c.pending}</td>
                          <td>
                            <Badge variant={c.failed > 0 ? 'error' : 'neutral'} size="sm">
                              {c.failed}
                            </Badge>
                          </td>
                          <td>
                            <Badge variant={c.not_configured > 0 ? 'warning' : 'neutral'} size="sm">
                              {c.not_configured}
                            </Badge>
                          </td>
                          <td>{c.skipped}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <div
                className="nm-actions"
                style={{ justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap' }}
              >
                <span className="nm-muted" style={{ fontSize: '0.85rem' }}>
                  {guardianNotifs.channels.whatsapp.not_configured > 0
                    ? 'WhatsApp Cloud API credentials are not yet configured on the backend; verified WhatsApp alerts are marked Not Configured.'
                    : 'Delivery status upgrades from Sent/Accepted to Delivered when signed provider webhooks confirm delivery.'}
                </span>
                {guardianNotifs.totals.retryable_failed > 0 && (
                  <Button
                    size="sm"
                    variant="primary"
                    disabled={retryingNotifs}
                    onClick={() => void handleRetryNotifications()}
                  >
                    {retryingNotifs
                      ? 'Retrying...'
                      : `Retry Failed Notifications (${guardianNotifs.totals.retryable_failed})`}
                  </Button>
                )}
              </div>
            </>
          )}
        </Card>
      )}

      <Card
        title="Student Submission Status"
        subtitle="Unsubmitted assignments are clearly separated from OCR/evaluation states."
      >
        <div className="nm-actions" style={{ marginBottom: 'var(--space-4)' }}>
          <input
            type="search"
            className="nm-input__field"
            style={{ maxWidth: '240px' }}
            placeholder="Search name or NYM ID..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select
            className="nm-select"
            style={{ maxWidth: '200px' }}
            aria-label="Filter by submission status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All Statuses</option>
            <option value="not_submitted">Not Submitted</option>
            <option value="ready_for_teacher_review">Ready for Review</option>
            <option value="needs_manual_transcription">Needs Manual Transcription</option>
            <option value="evaluation_unavailable">Manual Review Required</option>
            <option value="review_in_progress">Review in Progress</option>
            <option value="reviewed">Reviewed (Unreleased)</option>
            <option value="released">Released</option>
          </select>
          <select
            className="nm-select"
            style={{ maxWidth: '170px' }}
            aria-label="Filter by timeliness"
            value={timeliness}
            onChange={(e) => setTimeliness(e.target.value)}
          >
            <option value="">All Timeliness</option>
            <option value="on_time">On Time</option>
            <option value="late">Late</option>
            <option value="not_submitted">Not Submitted</option>
          </select>
          <select
            className="nm-select"
            style={{ maxWidth: '170px' }}
            aria-label="Sort by submission time"
            value={sort}
            onChange={(e) => setSort(e.target.value as 'asc' | 'desc')}
          >
            <option value="desc">Newest First</option>
            <option value="asc">Oldest First</option>
          </select>
        </div>

        {data.items.length === 0 ? (
          <EmptyState
            title="No Matching Student Records"
            description="Adjust search or filter criteria, or enroll students in this classroom."
          />
        ) : (
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Student</th>
                  <th>Student ID</th>
                  <th>Status</th>
                  <th>Timeliness</th>
                  <th>OCR / Eval</th>
                  <th>Review</th>
                  <th>Submitted At</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((row) => (
                  <tr key={row.student_actor_id}>
                    <td>
                      <strong>{row.student_name}</strong>
                    </td>
                    <td>
                      <code>{row.student_code || row.student_actor_id}</code>
                    </td>
                    <td>
                      <Badge
                        variant={
                          row.tracking_status === 'released'
                            ? 'success'
                            : row.tracking_status === 'not_submitted'
                              ? 'neutral'
                              : 'default'
                        }
                        size="sm"
                      >
                        {formatLabel(row.tracking_status)}
                      </Badge>
                    </td>
                    <td>
                      <Badge
                        variant={
                          row.timeliness === 'late'
                            ? 'warning'
                            : row.timeliness === 'on_time'
                              ? 'success'
                              : 'neutral'
                        }
                        size="sm"
                      >
                        {formatLabel(row.timeliness)}
                      </Badge>
                    </td>
                    <td>{formatLabel(row.ocr_evaluation_status)}</td>
                    <td>{formatLabel(row.teacher_review_status)}</td>
                    <td>
                      {row.submitted_at
                        ? new Date(row.submitted_at).toLocaleString()
                        : '—'}
                    </td>
                    <td>
                      <div className="nm-actions">
                        {row.submission_id && (
                          <Link to={`/teacher/review/${row.submission_id}`}>
                            <Button size="sm" variant="primary">Open Review</Button>
                          </Link>
                        )}
                        {row.student_profile_id && (
                          <Link to={`/teacher/students/${row.student_profile_id}/progress`}>
                            <Button size="sm" variant="secondary">History</Button>
                          </Link>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {reminderHistory && (
        <Card
          title="Missing-Assignment Reminder History"
          subtitle="Automatic guardian email reminders scheduled 24h before and 24h after the deadline (Asia/Kathmandu). Missing assignments are never auto-graded as zero."
          style={{ marginTop: 'var(--space-6)' }}
        >
          {reminderHistory.items.length === 0 ? (
            <EmptyState
              title="No Scheduled Reminders Yet"
              description="Published assignments with a deadline automatically schedule before-deadline and overdue reminders for unsubmitted students."
            />
          ) : (
            <div className="nm-table-wrap">
              <table className="nm-table">
                <thead>
                  <tr>
                    <th>Student</th>
                    <th>Assignment</th>
                    <th>Guardian Email</th>
                    <th>Reminder Type</th>
                    <th>Sent / Scheduled</th>
                    <th>Status</th>
                    <th>Failure / Note</th>
                  </tr>
                </thead>
                <tbody>
                  {reminderHistory.items.map((rem) => (
                    <tr key={rem.reminder_id}>
                      <td>
                        <strong>{rem.student_name}</strong>
                      </td>
                      <td>{rem.assignment_title}</td>
                      <td>
                        <code>{rem.masked_guardian_email || '—'}</code>
                      </td>
                      <td>
                        {rem.reminder_type === 'before_deadline'
                          ? '24h Before Deadline'
                          : '24h After Deadline (Overdue)'}
                      </td>
                      <td>
                        {rem.sent_at
                          ? new Date(rem.sent_at).toLocaleString()
                          : `Scheduled: ${new Date(rem.scheduled_for).toLocaleString()}`}
                      </td>
                      <td>
                        <Badge
                          variant={
                            rem.status === 'sent'
                              ? 'success'
                              : rem.status === 'failed'
                                ? 'error'
                                : rem.status === 'pending' || rem.status === 'processing'
                                  ? 'warning'
                                  : 'neutral'
                          }
                          size="sm"
                        >
                          {formatLabel(rem.status)}
                        </Badge>
                      </td>
                      <td style={{ fontSize: '0.84rem' }}>{rem.failure_reason || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
