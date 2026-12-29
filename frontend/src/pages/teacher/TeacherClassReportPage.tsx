import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card } from '../../components/ui';
import { ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';
import type { ClassPerformanceReportResponse } from '../../types/api';

export default function TeacherClassReportPage(): React.ReactElement | null {
  const { assignmentId } = useParams<{ assignmentId: string }>();
  const { actor } = useDemoAuth();
  const [report, setReport] = useState<ClassPerformanceReportResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!actor || !assignmentId) return;
    setLoading(true);
    setError(null);
    apiClient
      .getTeacherClassReport(actor, assignmentId)
      .then(setReport)
      .catch((err) =>
        setError(err instanceof ApiError ? err.detail : 'Failed to load class performance report.')
      )
      .finally(() => setLoading(false));
  }, [actor, assignmentId]);

  if (loading) return <LoadingState message="Generating teacher-confirmed class report..." />;
  if (error) return <ErrorBanner message={error} />;
  if (!report) return null;

  const stats = report.teacher_confirmed_statistics;

  return (
    <div style={{ display: 'grid', gap: 'var(--space-6)' }}>
      <div className="nm-page-header">
        <div>
          <h1>Class Progress: {report.assignment_title}</h1>
          <p>Subject: {report.subject}</p>
        </div>
        <Link to={`/teacher/assignments/${report.assignment_id}/tracking`}>
          <Button variant="secondary" size="sm">Back to Submissions</Button>
        </Link>
      </div>

      <InfoBanner title="Teacher-Confirmed Official Statistics" message={report.data_source_notice} />

      <div className="nm-grid nm-grid--3">
        <Card>
          <div className="nm-stat-label">Teacher-Approved Submissions</div>
          <div className="nm-stat-value">{stats.approved_submission_count}</div>
          <div className="nm-muted" style={{ fontSize: '0.82rem' }}>
            Pending unapproved AI drafts: {stats.pending_unapproved_ai_count}
          </div>
        </Card>
        <Card>
          <div className="nm-stat-label">Class Average</div>
          <div className="nm-stat-value">
            {stats.class_average_pct !== null ? `${stats.class_average_pct}%` : '—'}
          </div>
        </Card>
        <Card>
          <div className="nm-stat-label">Highest / Lowest</div>
          <div className="nm-stat-value">
            {stats.highest_pct !== null ? `${stats.highest_pct}%` : '—'} /{' '}
            {stats.lowest_pct !== null ? `${stats.lowest_pct}%` : '—'}
          </div>
        </Card>
      </div>

      <Card title="Question-Wise Success Rates (Teacher-Confirmed)">
        {stats.question_success_rates.length === 0 ? (
          <p className="nm-muted">Approve at least one submission to view question-level rates.</p>
        ) : (
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Question</th>
                  <th>Attempts</th>
                  <th>Average Score</th>
                </tr>
              </thead>
              <tbody>
                {stats.question_success_rates.map((q) => (
                  <tr key={q.question_id}>
                    <td>
                      <strong>Q{q.question_number}:</strong> {q.question_text}
                    </td>
                    <td>{q.attempts}</td>
                    <td>
                      <Badge variant={q.average_score_pct >= 70 ? 'success' : 'warning'} size="sm">
                        {q.average_score_pct}%
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <div className="nm-grid nm-grid--2">
        <Card title="Topics Students Are Finding Difficult" subtitle="Based on teacher-approved submissions.">
          <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
            {report.ai_assisted_insights.most_misunderstood_concepts.map((m, i) => (
              <li key={i}>
                <strong>{m.concept}</strong> ({m.occurrences} student(s))
              </li>
            ))}
            {report.ai_assisted_insights.most_misunderstood_concepts.length === 0 && (
              <li className="nm-muted">No recurring misconceptions detected yet.</li>
            )}
          </ul>
        </Card>
        <Card title="Students Needing Additional Support">
          <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
            {stats.students_needing_support.map((s) => (
              <li key={s.submission_id}>
                <strong>{s.student_name}</strong> — {s.final_marks}/{s.max_marks} ({s.percentage}%)
              </li>
            ))}
            {stats.students_needing_support.length === 0 && (
              <li className="nm-muted">No students currently below 50%.</li>
            )}
          </ul>
        </Card>
      </div>
    </div>
  );
}
