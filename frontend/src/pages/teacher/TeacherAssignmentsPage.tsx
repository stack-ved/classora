import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Button, Card } from '../../components/ui';
import { EmptyState, ErrorBanner, LoadingState } from '../../components/common/StateBanner';
import { AssignmentStatusBadge } from '../../components/common/StatusBadge';
import type { AssignmentResponse, AssignmentStatus } from '../../types/api';

export default function TeacherAssignmentsPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const [assignments, setAssignments] = useState<AssignmentResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const loadAssignments = useCallback(async () => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.listAssignments(actor);
      setAssignments(res.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load assignments.');
    } finally {
      setLoading(false);
    }
  }, [actor]);

  useEffect(() => {
    void loadAssignments();
  }, [loadAssignments]);

  const handleStatusChange = async (assignmentId: string, nextStatus: AssignmentStatus) => {
    if (!actor) return;
    setBusyId(assignmentId);
    setError(null);
    try {
      const updated = await apiClient.updateAssignmentStatus(actor, assignmentId, nextStatus);
      setAssignments((prev) =>
        prev.map((a) => (a.assignment_id === assignmentId ? updated : a))
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to update assignment status.');
    } finally {
      setBusyId(null);
    }
  };

  if (loading) return <LoadingState message="Loading your assignments..." />;

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>Assignments</h1>
          <p>Manage assignment availability and monitor student submissions.</p>
        </div>
        <Link to="/teacher/assignments/new">
          <Button variant="primary">Create Assignment</Button>
        </Link>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadAssignments()} />}

      {assignments.length === 0 ? (
        <EmptyState
          title="No Assignments Yet"
          description="Create your first mathematics assignment so students can upload their solutions."
          action={
            <Link to="/teacher/assignments/new">
              <Button variant="primary">Create Assignment</Button>
            </Link>
          }
        />
      ) : (
        <Card>
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Title</th>
                  <th>Questions</th>
                  <th>Max Marks</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {assignments.map((a) => (
                  <tr key={a.assignment_id}>
                    <td>
                      <strong>{a.title}</strong>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                        <code>{a.assignment_id}</code>
                      </div>
                    </td>
                    <td>{a.questions.length}</td>
                    <td>{a.total_max_marks}</td>
                    <td><AssignmentStatusBadge status={a.status} /></td>
                    <td>
                      <div className="nm-actions">
                        {a.status === 'draft' && (
                          <Button
                            size="sm"
                            variant="primary"
                            disabled={busyId === a.assignment_id}
                            onClick={() => void handleStatusChange(a.assignment_id, 'open')}
                          >
                            Open
                          </Button>
                        )}
                        {a.status === 'open' && (
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={busyId === a.assignment_id}
                            onClick={() => void handleStatusChange(a.assignment_id, 'closed')}
                          >
                            Close
                          </Button>
                        )}
                        {a.status === 'closed' && (
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={busyId === a.assignment_id}
                            onClick={() => void handleStatusChange(a.assignment_id, 'open')}
                          >
                            Reopen
                          </Button>
                        )}
                        {a.status !== 'archived' && (
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={busyId === a.assignment_id}
                            onClick={() => void handleStatusChange(a.assignment_id, 'archived')}
                          >
                            Archive
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
