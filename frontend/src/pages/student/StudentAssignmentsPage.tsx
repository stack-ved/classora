import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Button, Card } from '../../components/ui';
import { EmptyState, ErrorBanner, LoadingState } from '../../components/common/StateBanner';
import { AssignmentStatusBadge } from '../../components/common/StatusBadge';
import type { AssignmentResponse, SubmissionStudentResponse } from '../../types/api';

export default function StudentAssignmentsPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const [assignments, setAssignments] = useState<AssignmentResponse[]>([]);
  const [submittedIds, setSubmittedIds] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const [assignRes, subRes] = await Promise.all([
        apiClient.listAssignments(actor),
        apiClient.listMySubmissions(actor),
      ]);
      setAssignments(assignRes.items);
      setSubmittedIds(
        new Set(subRes.items.map((s: SubmissionStudentResponse) => s.assignment_id))
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load open assignments.');
    } finally {
      setLoading(false);
    }
  }, [actor]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  if (loading) return <LoadingState message="Loading available assignments..." />;

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>Available Assignments</h1>
          <p>Open assignments currently accepting PDF, PNG, or JPEG submissions.</p>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadData()} />}

      {assignments.length === 0 ? (
        <EmptyState
          title="No Open Assignments"
          description="Your teacher has not opened any assignments yet."
        />
      ) : (
        <div className="nm-grid nm-grid--2">
          {assignments.map((a) => {
            const alreadySubmitted = submittedIds.has(a.assignment_id);
            return (
              <Card
                key={a.assignment_id}
                title={a.title}
                subtitle={`Max Marks: ${a.total_max_marks} • ${a.questions.length} question(s)`}
                footer={
                  <div className="nm-actions" style={{ justifyContent: 'space-between' }}>
                    <AssignmentStatusBadge status={a.status} />
                    {alreadySubmitted ? (
                      <Link to="/student/submissions">
                        <Button variant="secondary" size="sm">Already Submitted</Button>
                      </Link>
                    ) : (
                      <Link to={`/student/assignments/${a.assignment_id}/submit`}>
                        <Button variant="primary" size="sm">Submit Work</Button>
                      </Link>
                    )}
                  </div>
                }
              >
                <p style={{ fontSize: 'var(--text-sm)', marginBottom: 'var(--space-2)' }}>
                  {a.description || 'Show all steps clearly.'}
                </p>
                {a.questions.map((q) => (
                  <div
                    key={q.question_id}
                    style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text)' }}
                  >
                    <strong>{q.question_id}:</strong> {q.prompt} ({q.max_marks} marks)
                  </div>
                ))}
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
