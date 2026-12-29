import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Button, Card } from '../../components/ui';
import { EmptyState, ErrorBanner, LoadingState } from '../../components/common/StateBanner';
import { SubmissionStatusBadge } from '../../components/common/StatusBadge';
import type { SubmissionStudentResponse } from '../../types/api';

export default function StudentSubmissionsPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const [items, setItems] = useState<SubmissionStudentResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.listMySubmissions(actor);
      setItems(res.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load your submissions.');
    } finally {
      setLoading(false);
    }
  }, [actor]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  if (loading) return <LoadingState message="Loading your submissions..." />;

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>My Submissions</h1>
          <p>Track submission progress. Marks remain hidden until your teacher releases them.</p>
        </div>
        <Link to="/student/assignments">
          <Button variant="primary" size="sm">Available Assignments</Button>
        </Link>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadData()} />}

      {items.length === 0 ? (
        <EmptyState
          title="No Submissions Yet"
          description="Select an open assignment to upload your mathematical work."
          action={
            <Link to="/student/assignments">
              <Button variant="primary">Browse Assignments</Button>
            </Link>
          }
        />
      ) : (
        <Card>
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Submission</th>
                  <th>Assignment</th>
                  <th>File</th>
                  <th>Status</th>
                  <th>Result</th>
                </tr>
              </thead>
              <tbody>
                {items.map((sub) => (
                  <tr key={sub.submission_id}>
                    <td><code>{sub.submission_id}</code></td>
                    <td><code>{sub.assignment_id}</code></td>
                    <td>{sub.document_metadata.filename}</td>
                    <td><SubmissionStatusBadge status={sub.status} /></td>
                    <td>
                      {sub.is_released ? (
                        <Link to="/student/results">
                          <Button variant="primary" size="sm">View Released Result</Button>
                        </Link>
                      ) : (
                        <span style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                          Awaiting teacher release
                        </span>
                      )}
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
