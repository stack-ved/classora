import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Button, Card } from '../../components/ui';
import { EmptyState, ErrorBanner, LoadingState } from '../../components/common/StateBanner';
import { SubmissionStatusBadge } from '../../components/common/StatusBadge';
import type { SubmissionTeacherResponse } from '../../types/api';

export default function TeacherReleasedResultsPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const [released, setReleased] = useState<SubmissionTeacherResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadReleased = useCallback(async () => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const assignRes = await apiClient.listAssignments(actor);
      const subLists = await Promise.all(
        assignRes.items.map((a) => apiClient.listAssignmentSubmissions(actor, a.assignment_id))
      );
      const allReleased = subLists
        .flatMap((res) => res.items)
        .filter((s) => s.status === 'released');
      setReleased(allReleased);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load released results.');
    } finally {
      setLoading(false);
    }
  }, [actor]);

  useEffect(() => {
    void loadReleased();
  }, [loadReleased]);

  if (loading) return <LoadingState message="Loading released results..." />;

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>Released Results</h1>
          <p>Overview of teacher-approved submissions released to students.</p>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadReleased()} />}

      {released.length === 0 ? (
        <EmptyState
          title="No Released Results Yet"
          description="Approve and release reviewed submissions from the Review Queue."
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
                  <th>Confirmed Marks</th>
                  <th>Status</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {released.map((sub) => (
                  <tr key={sub.submission_id}>
                    <td><code>{sub.submission_id}</code></td>
                    <td><code>{sub.assignment_id}</code></td>
                    <td>{sub.student_id}</td>
                    <td>
                      {sub.teacher_review
                        ? `${sub.teacher_review.confirmed_total_marks} / ${sub.teacher_review.max_marks}`
                        : '-'}
                    </td>
                    <td><SubmissionStatusBadge status={sub.status} /></td>
                    <td>
                      <Link to={`/teacher/review/${sub.submission_id}`}>
                        <Button variant="secondary" size="sm">View</Button>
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
