import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card } from '../../components/ui';
import { ErrorBanner, LoadingState } from '../../components/common/StateBanner';
import type { StudentApprovedFeedbackResponse } from '../../types/api';

export default function StudentAIFeedbackPage(): React.ReactElement | null {
  const { submissionId } = useParams<{ submissionId: string }>();
  const { actor } = useDemoAuth();
  const [data, setData] = useState<StudentApprovedFeedbackResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actor || !submissionId) return;
    setLoading(true);
    setError(null);
    apiClient
      .getStudentApprovedFeedback(actor, submissionId)
      .then(setData)
      .catch((err) =>
        setError(
          err instanceof ApiError
            ? err.detail
            : 'Teacher-approved feedback is not yet available for this submission.'
        )
      )
      .finally(() => setLoading(false));
  }, [actor, submissionId]);

  if (loading) return <LoadingState message="Loading your teacher-approved feedback..." />;
  if (error) {
    return (
      <div>
        <ErrorBanner message={error} />
        <Link to="/student/results">
          <Button variant="secondary" size="sm">Back to Results</Button>
        </Link>
      </div>
    );
  }
  if (!data) return null;

  return (
    <div style={{ display: 'grid', gap: 'var(--space-6)' }}>
      <div className="nm-page-header">
        <div>
          <h1>Teacher-Approved Feedback Report</h1>
          <p>
            Subject: {data.subject} &bull; Published:{' '}
            {data.published_at ? new Date(data.published_at).toLocaleString() : '—'}
          </p>
        </div>
        <Link to="/student/results">
          <Button variant="secondary" size="sm">Back to Results</Button>
        </Link>
      </div>

      <div className="nm-grid nm-grid--3">
        <Card>
          <div className="nm-stat-label">Teacher-Approved Score</div>
          <div className="nm-stat-value">
            {data.final_marks} / {data.max_marks}
          </div>
        </Card>
        <Card>
          <div className="nm-stat-label">Overall Percentage</div>
          <div className="nm-stat-value">{data.percentage}%</div>
        </Card>
        <Card>
          <div className="nm-stat-label">Teacher Comments</div>
          <p style={{ margin: '0.35rem 0 0', fontSize: '0.9rem' }}>
            {data.teacher_comments || 'Great effort! Review the detailed solutions below.'}
          </p>
        </Card>
      </div>

      <div style={{ display: 'grid', gap: 'var(--space-4)' }}>
        {data.questions.map((q) => (
          <Card
            key={q.question_id}
            title={`Question ${q.question_number} — ${q.final_marks} / ${q.max_marks} marks`}
            subtitle={q.question_text}
          >
            <div style={{ marginBottom: '0.6rem' }}>
              <Badge variant={q.final_marks >= q.max_marks ? 'success' : 'default'} size="sm">
                {q.status.replace(/_/g, ' ')}
              </Badge>
            </div>
            <p style={{ margin: '0 0 0.5rem', fontSize: '0.9rem' }}>
              <strong>Your Answer:</strong> {q.student_answer || '(Not answered)'}
            </p>
            <p style={{ margin: '0 0 0.5rem', fontSize: '0.9rem' }}>
              <strong>Teacher-Approved Feedback:</strong> {q.teacher_feedback}
            </p>
            {q.mistake_diagnosis && (
              <div style={{ padding: '0.85rem', borderRadius: '10px', background: 'rgba(15, 82, 186, 0.06)', fontSize: '0.88rem', display: 'grid', gap: '0.4rem' }}>
                {q.mistake_diagnosis.what_is_wrong && (
                  <div><strong>What to Improve:</strong> {q.mistake_diagnosis.what_is_wrong}</div>
                )}
                {q.mistake_diagnosis.why_it_is_wrong && (
                  <div><strong>Explanation:</strong> {q.mistake_diagnosis.why_it_is_wrong}</div>
                )}
                {q.correct_answer && (
                  <div><strong>Correct Answer:</strong> {q.correct_answer}</div>
                )}
                {q.mistake_diagnosis.step_by_step_solution.length > 0 && (
                  <div>
                    <strong>Step-by-Step Solution:</strong>
                    <ol style={{ margin: '0.25rem 0 0 1.25rem', padding: 0 }}>
                      {q.mistake_diagnosis.step_by_step_solution.map((s, idx) => (
                        <li key={idx}>{s}</li>
                      ))}
                    </ol>
                  </div>
                )}
                {q.mistake_diagnosis.how_to_avoid_next_time && (
                  <div><strong>Tip for Next Time:</strong> {q.mistake_diagnosis.how_to_avoid_next_time}</div>
                )}
              </div>
            )}
          </Card>
        ))}
      </div>

      <div className="nm-grid nm-grid--2">
        <Card title="Your Strengths">
          <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
            {data.strengths.map((s, i) => (
              <li key={i} style={{ marginBottom: '0.35rem' }}>{s}</li>
            ))}
          </ul>
        </Card>
        <Card title="Concepts to Revise">
          <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
            {(data.conceptual_weaknesses.length > 0
              ? data.conceptual_weaknesses
              : data.improvement_plan.concepts_to_revise || []
            ).map((c, i) => (
              <li key={i} style={{ marginBottom: '0.35rem' }}>{c}</li>
            ))}
          </ul>
        </Card>
      </div>

      {data.improvement_plan.practice_questions && data.improvement_plan.practice_questions.length > 0 && (
        <Card title="Personalized Practice Plan" subtitle="Try these targeted practice questions with step-by-step hints.">
          <div style={{ display: 'grid', gap: 'var(--space-3)' }}>
            {data.improvement_plan.practice_questions.map((pq, i) => (
              <div key={i} style={{ padding: '0.75rem', border: '1px solid var(--color-border)', borderRadius: '10px' }}>
                <div style={{ fontWeight: 600, marginBottom: '0.3rem' }}>
                  {i + 1}. [{pq.topic}] {pq.question}
                </div>
                {pq.hints.length > 0 && (
                  <details>
                    <summary style={{ cursor: 'pointer', fontSize: '0.85rem', color: 'var(--color-primary)' }}>
                      Show Hints
                    </summary>
                    <ul style={{ margin: '0.35rem 0 0 1.2rem', fontSize: '0.85rem' }}>
                      {pq.hints.map((h, j) => (
                        <li key={j}>{h}</li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
