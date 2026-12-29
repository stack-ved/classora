import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card } from '../../components/ui';
import { EmptyState, ErrorBanner, LoadingState } from '../../components/common/StateBanner';
import type {
  IndividualStudentReportPreview,
  TeacherStudentProgressResponse,
} from '../../types/api';

function formatLabel(raw: string): string {
  return raw.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

export default function TeacherStudentProgressPage(): React.ReactElement | null {
  const { studentProfileId } = useParams<{ studentProfileId: string }>();
  const { actor } = useDemoAuth();

  const [progress, setProgress] = useState<TeacherStudentProgressResponse | null>(null);
  const [reportPreview, setReportPreview] = useState<IndividualStudentReportPreview | null>(null);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadProgress = useCallback(async () => {
    if (!actor || !studentProfileId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.getTeacherStudentProgress(actor, studentProfileId);
      setProgress(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load student progress.');
    } finally {
      setLoading(false);
    }
  }, [actor, studentProfileId]);

  useEffect(() => {
    void loadProgress();
  }, [loadProgress]);

  const handlePreviewReport = async () => {
    if (!actor || !studentProfileId) return;
    setError(null);
    try {
      const prev = await apiClient.previewIndividualStudentReport(actor, studentProfileId);
      setReportPreview(prev);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Unable to preview student report.');
    }
  };

  const handleDownloadStudentReport = async () => {
    if (!actor || !studentProfileId) return;
    setDownloadingPdf(true);
    setError(null);
    try {
      const blob = await apiClient.downloadIndividualStudentReportPdf(actor, studentProfileId);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `classora_student_report_${progress?.student_code || studentProfileId}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to download student report PDF.');
    } finally {
      setDownloadingPdf(false);
    }
  };

  if (loading) return <LoadingState message="Loading student progress history..." />;
  if (error) return <ErrorBanner message={error} onRetry={() => void loadProgress()} />;
  if (!progress) return null;

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>{progress.student_name}</h1>
          <p>
            Permanent Classora Student ID:{' '}
            <Badge variant="default" size="sm">{progress.student_code}</Badge>
          </p>
        </div>
        <div className="nm-actions">
          <Button variant="secondary" size="sm" onClick={() => void handlePreviewReport()}>
            Preview Report
          </Button>
          <Button
            variant="primary"
            size="sm"
            disabled={downloadingPdf}
            onClick={() => void handleDownloadStudentReport()}
          >
            {downloadingPdf ? 'Generating PDF...' : 'Download Student Report'}
          </Button>
          <Link to="/teacher/classrooms">
            <Button variant="secondary" size="sm">Back to Classrooms</Button>
          </Link>
        </div>
      </div>

      {reportPreview && (
        <div style={{ marginBottom: 'var(--space-6)' }}>
          <Card
            title="Academic Performance Report Preview"
            subtitle={`Reporting Period: ${reportPreview.reporting_period} • Official Average: ${
              reportPreview.performance_summary.average_percentage !== null
                ? `${reportPreview.performance_summary.average_percentage}%`
                : 'Not available yet'
            }`}
          >
            <p style={{ margin: '0 0 var(--space-3)', fontSize: '0.9rem' }}>
              {reportPreview.performance_summary.overall_summary}
            </p>
            <div className="nm-actions">
              <Button variant="primary" size="sm" disabled={downloadingPdf} onClick={() => void handleDownloadStudentReport()}>
                Download PDF
              </Button>
              <Button variant="secondary" size="sm" onClick={() => setReportPreview(null)}>
                Close Preview
              </Button>
            </div>
          </Card>
        </div>
      )}

      <div className="nm-grid nm-grid--3" style={{ marginBottom: 'var(--space-6)' }}>
        <Card>
          <div className="nm-stat-label">Eligible Assignments</div>
          <div className="nm-stat-value">{progress.total_eligible_assignments}</div>
        </Card>
        <Card>
          <div className="nm-stat-label">Submitted / Pending</div>
          <div className="nm-stat-value">
            {progress.submitted_assignments} / {progress.pending_assignments}
          </div>
        </Card>
        <Card>
          <div className="nm-stat-label">Late / Reviewed / Released</div>
          <div className="nm-stat-value">
            {progress.late_submissions} / {progress.reviewed_assignments} /{' '}
            {progress.released_results}
          </div>
        </Card>
      </div>

      <div style={{ marginBottom: 'var(--space-6)' }}>
        <Card title="Enrolled Classrooms (Your Classrooms)">
          <div className="nm-actions">
            {progress.enrolled_classrooms.map((c) => (
              <Link key={c.classroom_id} to={`/teacher/classrooms/${c.classroom_id}`}>
                <Badge variant="neutral">
                  {c.name} ({c.subject} • {c.grade_level})
                </Badge>
              </Link>
            ))}
          </div>
        </Card>
      </div>

      <Card title="Assignment History">
        {progress.history.length === 0 ? (
          <EmptyState
            title="No Assignments Yet"
            description="Published assignments in this student's enrolled classrooms will appear here."
          />
        ) : (
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Assignment</th>
                  <th>Classroom</th>
                  <th>Status</th>
                  <th>Timeliness</th>
                  <th>Confirmed Marks</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {progress.history.map((item) => (
                  <tr key={item.assignment_id}>
                    <td><strong>{item.assignment_title}</strong></td>
                    <td>{item.classroom_name}</td>
                    <td>
                      <Badge
                        variant={
                          item.is_released
                            ? 'success'
                            : item.tracking_status === 'not_submitted'
                              ? 'neutral'
                              : 'default'
                        }
                        size="sm"
                      >
                        {formatLabel(item.tracking_status)}
                      </Badge>
                    </td>
                    <td>
                      {item.submission_id
                        ? item.is_late
                          ? 'Late'
                          : 'On Time'
                        : 'Not Submitted'}
                    </td>
                    <td>
                      {item.confirmed_marks != null
                        ? `${item.confirmed_marks} / ${item.max_marks}`
                        : `— / ${item.max_marks}`}
                    </td>
                    <td>
                      {item.submission_id ? (
                        <Link to={`/teacher/review/${item.submission_id}`}>
                          <Button size="sm" variant="primary">Open Submission</Button>
                        </Link>
                      ) : (
                        <span style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                          Pending
                        </span>
                      )}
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
