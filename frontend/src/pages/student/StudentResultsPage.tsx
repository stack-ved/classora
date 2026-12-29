import React, { useCallback, useEffect, useState } from 'react';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Card } from '../../components/ui';
import { EmptyState, ErrorBanner, LoadingState } from '../../components/common/StateBanner';
import type { StudentResultResponse } from '../../types/api';

export default function StudentResultsPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const [results, setResults] = useState<StudentResultResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadResults = useCallback(async () => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.listMyResults(actor);
      setResults(res.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load released results.');
    } finally {
      setLoading(false);
    }
  }, [actor]);

  useEffect(() => {
    void loadResults();
  }, [loadResults]);

  if (loading) return <LoadingState message="Loading released results..." />;

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>Released Results</h1>
          <p>Only teacher-approved and explicitly released marks and feedback appear here.</p>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadResults()} />}

      {results.length === 0 ? (
        <EmptyState
          title="No Released Results Yet"
          description="Your teacher will release your final marks and feedback after completing review."
        />
      ) : (
        <div className="nm-grid nm-grid--2">
          {results.map((res) => (
            <Card
              key={res.submission_id}
              title={`Assignment: ${res.assignment_id}`}
              subtitle={`Reviewed by ${res.reviewed_by_teacher_id}`}
              footer={
                <div className="nm-actions" style={{ justifyContent: 'space-between' }}>
                  <Badge variant="success">Teacher Approved &amp; Released</Badge>
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                    {new Date(res.released_at).toLocaleString()}
                  </span>
                </div>
              }
            >
              <div style={{ marginBottom: 'var(--space-3)' }}>
                <div className="nm-stat-label">Confirmed Score</div>
                <div className="nm-stat-value">
                  {res.confirmed_total_marks} / {res.max_marks}
                </div>
              </div>

              <div style={{ marginBottom: 'var(--space-3)', fontSize: 'var(--text-sm)' }}>
                <strong>Question Breakdown:</strong>
                <ul style={{ paddingLeft: 'var(--space-5)', marginTop: 'var(--space-1)' }}>
                  {res.question_results.map((q) => (
                    <li key={q.question_id}>
                      {q.question_id}: <strong>{q.confirmed_marks}</strong> / {q.max_marks}
                    </li>
                  ))}
                </ul>
              </div>

              <div style={{ fontSize: 'var(--text-sm)' }}>
                <strong>Teacher Feedback:</strong>
                <p style={{ marginTop: 'var(--space-1)' }}>{res.teacher_feedback}</p>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
