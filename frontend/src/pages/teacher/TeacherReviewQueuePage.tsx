import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Button, Card } from '../../components/ui';
import { EmptyState, ErrorBanner, LoadingState } from '../../components/common/StateBanner';
import { SubmissionStatusBadge } from '../../components/common/StatusBadge';
import type { SubmissionTeacherResponse } from '../../types/api';

export default function TeacherReviewQueuePage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const [items, setItems] = useState<SubmissionTeacherResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadQueue = useCallback(async () => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.getTeacherReviewQueue(actor);
      setItems(res.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load review queue.');
    } finally {
      setLoading(false);
    }
  }, [actor]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  if (loading) return <LoadingState message="Loading teacher review queue..." />;

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>Review Queue</h1>
          <p>Inspect original student documents, provisional marks, and confirm final grades.</p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => void loadQueue()}>
          Refresh
        </Button>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadQueue()} />}

      {items.length === 0 ? (
        <EmptyState
          title="Review Queue Empty"
          description="Submitted student assignments awaiting teacher review will appear here."
        />
      ) : (
        <Card>
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Submission</th>
                  <th>Assignment</th>
                  <th>Student</th>
                  <th>Provisional Marks</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {items.map((sub) => (
                  <tr key={sub.submission_id}>
                    <td><code>{sub.submission_id}</code></td>
                    <td><code>{sub.assignment_id}</code></td>
                    <td>{sub.student_id}</td>
                    <td>
                      {sub.provisional_evaluation?.provisional_awarded_marks != null
                        ? `${sub.provisional_evaluation.provisional_awarded_marks} / ${sub.provisional_evaluation.max_marks}`
                        : 'Manual review'}
                    </td>
                    <td><SubmissionStatusBadge status={sub.status} /></td>
                    <td>
                      <Link to={`/teacher/review/${sub.submission_id}`}>
                        <Button variant="primary" size="sm">Open Workspace</Button>
                      </Link>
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
