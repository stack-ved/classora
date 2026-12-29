import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card } from '../../components/ui';
import { EmptyState, ErrorBanner, LoadingState } from '../../components/common/StateBanner';
import type { ClassroomResponse, TeacherWorkbenchResponse } from '../../types/api';

function formatLabel(raw: string): string {
  return raw.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

export default function TeacherDashboardPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const navigate = useNavigate();
  const [workbench, setWorkbench] = useState<TeacherWorkbenchResponse | null>(null);
  const [classrooms, setClassrooms] = useState<ClassroomResponse[]>([]);

  // Inbox filters & sort
  const [search, setSearch] = useState('');
  const [classroomId, setClassroomId] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [reviewStatus, setReviewStatus] = useState('');
  const [sort, setSort] = useState<'newest' | 'oldest' | 'student'>('newest');

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const [wb, clsRes] = await Promise.all([
        apiClient.getTeacherWorkbench(actor, {
          q: search,
          classroomId,
          statusFilter,
          reviewStatus,
          sort,
        }),
        apiClient.listTeacherClassrooms(actor),
      ]);
      setWorkbench(wb);
      setClassrooms(clsRes.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load teacher workbench.');
    } finally {
      setLoading(false);
    }
  }, [actor, search, classroomId, statusFilter, reviewStatus, sort]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  if (loading && !workbench) return <LoadingState message="Loading teacher workbench..." />;
  if (error && !workbench) return <ErrorBanner message={error} onRetry={() => void loadData()} />;
  if (!workbench) return <LoadingState message="Loading..." />;

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>Teacher Workbench</h1>
          <p>
            Unified workspace for managing submissions, inspecting mathematical evaluations, and
            publishing teacher-approved feedback.
          </p>
        </div>
        <div className="nm-actions">
          <Button variant="primary" onClick={() => navigate('/teacher/assignments/new')}>
            Create Assignment
          </Button>
          <Button variant="secondary" onClick={() => navigate('/teacher/classrooms')}>
            Manage Classrooms
          </Button>
        </div>
      </div>

      {error && <ErrorBanner message={error} />}

      <div className="nm-grid nm-grid--3" style={{ marginBottom: 'var(--space-6)' }}>
        <Card>
          <div className="nm-stat-label">Total Assignments</div>
          <div className="nm-stat-value">{workbench.total_assignments}</div>
        </Card>
        <Card>
          <div className="nm-stat-label">Pending Submissions</div>
          <div className="nm-stat-value">{workbench.pending_submissions}</div>
        </Card>
        <Card>
          <div className="nm-stat-label">Awaiting Teacher Review</div>
          <div className="nm-stat-value">{workbench.awaiting_teacher_review}</div>
        </Card>
        <Card>
          <div className="nm-stat-label">Evaluated Submissions</div>
          <div className="nm-stat-value">{workbench.evaluated_submissions}</div>
        </Card>
        <Card>
          <div className="nm-stat-label">Recently Returned</div>
          <div className="nm-stat-value">{workbench.recently_returned}</div>
        </Card>
        <Card>
          <div className="nm-stat-label">Upcoming Deadlines</div>
          <div className="nm-stat-value">{workbench.upcoming_deadlines.length}</div>
        </Card>
      </div>

      {workbench.upcoming_deadlines.length > 0 && (
        <div style={{ marginBottom: 'var(--space-6)' }}>
          <Card
            title="Upcoming Deadlines"
            subtitle="Open assignments ordered by nearest submission deadline."
          >
            <div className="nm-table-wrap">
              <table className="nm-table">
                <thead>
                  <tr>
                    <th>Assignment</th>
                    <th>Classroom</th>
                    <th>Deadline</th>
                    <th>Submitted / Pending</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {workbench.upcoming_deadlines.map((d) => (
                    <tr key={d.assignment_id}>
                      <td><strong>{d.title}</strong></td>
                      <td>{d.classroom_name || 'General'}</td>
                      <td>{new Date(d.due_at).toLocaleString()}</td>
                      <td>
                        {d.submitted_count} / {d.pending_count}
                      </td>
                      <td>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => navigate(`/teacher/assignments/${d.assignment_id}/tracking`)}
                        >
                          Track
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}

      <Card
        title={`Submission Inbox (${workbench.inbox_total})`}
        subtitle="AI suggestions remain provisional until you inspect, approve, and publish feedback."
      >
        <div className="nm-actions" style={{ marginBottom: 'var(--space-4)' }}>
          <input
            type="search"
            className="nm-input__field"
            style={{ maxWidth: '240px' }}
            placeholder="Search student, NYM ID, assignment..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select
            className="nm-select"
            style={{ maxWidth: '180px' }}
            aria-label="Filter by classroom"
            value={classroomId}
            onChange={(e) => setClassroomId(e.target.value)}
          >
            <option value="">All Classrooms</option>
            {classrooms.map((c) => (
              <option key={c.classroom_id} value={c.classroom_id}>
                {c.name}
              </option>
            ))}
          </select>
          <select
            className="nm-select"
            style={{ maxWidth: '190px' }}
            aria-label="Filter by evaluation status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All Evaluation States</option>
            <option value="ready_for_teacher_review">Ready for Review</option>
            <option value="needs_manual_transcription">Needs Manual Transcription</option>
            <option value="evaluation_unavailable">Manual Review Required</option>
            <option value="review_in_progress">Review in Progress</option>
            <option value="reviewed">Reviewed (Unreleased)</option>
            <option value="released">Published / Released</option>
          </select>
          <select
            className="nm-select"
            style={{ maxWidth: '160px' }}
            aria-label="Filter by review status"
            value={reviewStatus}
            onChange={(e) => setReviewStatus(e.target.value)}
          >
            <option value="">All Review States</option>
            <option value="pending">Pending Review</option>
            <option value="in_progress">In Progress</option>
            <option value="reviewed">Reviewed</option>
            <option value="approved">Approved</option>
            <option value="released">Released</option>
          </select>
          <select
            className="nm-select"
            style={{ maxWidth: '150px' }}
            aria-label="Sort inbox"
            value={sort}
            onChange={(e) => setSort(e.target.value as 'newest' | 'oldest' | 'student')}
          >
            <option value="newest">Newest First</option>
            <option value="oldest">Oldest First</option>
            <option value="student">Student Name</option>
          </select>
        </div>

        {workbench.inbox.length === 0 ? (
          <EmptyState
            title="No Submissions Found"
            description="Student submissions matching your active filters will appear here."
          />
        ) : (
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Student</th>
                  <th>Assignment</th>
                  <th>Classroom</th>
                  <th>Submitted</th>
                  <th>OCR</th>
                  <th>Evaluation</th>
                  <th>Review</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {workbench.inbox.map((item) => (
                  <tr key={item.submission_id}>
                    <td>
                      <strong>{item.student_name}</strong>
                      {item.student_code && (
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                          <code>{item.student_code}</code>
                        </div>
                      )}
                    </td>
                    <td>{item.assignment_title}</td>
                    <td>{item.classroom_name || 'General'}</td>
                    <td>
                      <div>{new Date(item.submitted_at).toLocaleString()}</div>
                      {item.is_late && (
                        <Badge variant="warning" size="sm">Late</Badge>
                      )}
                    </td>
                    <td>{formatLabel(item.ocr_status)}</td>
                    <td>
                      <Badge
                        variant={
                          item.evaluation_status === 'released'
                            ? 'success'
                            : item.evaluation_status === 'reviewed'
                              ? 'warning'
                              : 'default'
                        }
                        size="sm"
                      >
                        {formatLabel(item.evaluation_status)}
                      </Badge>
                    </td>
                    <td>{formatLabel(item.review_status)}</td>
                    <td>
                      <Button
                        variant="primary"
                        size="sm"
                        onClick={() => navigate(`/teacher/review/${item.submission_id}`)}
                      >
                        Open Workspace
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
