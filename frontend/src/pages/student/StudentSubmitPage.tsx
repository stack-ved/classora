import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card } from '../../components/ui';
import { ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';
import type { AssignmentResponse, SubmissionUploadResponse } from '../../types/api';

export default function StudentSubmitPage(): React.ReactElement {
  const { assignmentId } = useParams<{ assignmentId: string }>();
  const { actor } = useDemoAuth();
  const navigate = useNavigate();

  const [assignment, setAssignment] = useState<AssignmentResponse | null>(null);
  const [identityComplete, setIdentityComplete] = useState<boolean>(true);
  const [missingFields, setMissingFields] = useState<string[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SubmissionUploadResponse | null>(null);

  useEffect(() => {
    if (!actor || !assignmentId) return;
    setLoading(true);
    Promise.all([
      apiClient.getAssignment(actor, assignmentId),
      apiClient.getMyStudentProfile(actor).catch(() => null),
    ])
      .then(([res, prof]) => {
        setAssignment(res);
        if (prof) {
          setIdentityComplete(Boolean(prof.is_identity_complete));
          setMissingFields(prof.missing_identity_fields ?? []);
        }
      })
      .catch((err) =>
        setError(err instanceof ApiError ? err.detail : 'Failed to load assignment.')
      )
      .finally(() => setLoading(false));
  }, [actor, assignmentId]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor || !assignmentId || !file) return;
    setUploading(true);
    setError(null);
    try {
      const res = await apiClient.submitAssignmentDocument(actor, assignmentId, file);
      setResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to upload submission.');
    } finally {
      setUploading(false);
    }
  };

  if (loading) return <LoadingState message="Loading assignment details..." />;

  return (
    <div style={{ maxWidth: 'var(--container-narrow)', margin: '0 auto' }}>
      <div className="nm-page-header">
        <div>
          <h1>Submit Assignment</h1>
          <p>{assignment ? assignment.title : assignmentId}</p>
        </div>
        <Link to="/student/assignments">
          <Button variant="secondary" size="sm">Back</Button>
        </Link>
      </div>

      {error && <ErrorBanner message={error} />}

      {!identityComplete && (
        <div style={{ marginBottom: 'var(--space-4)' }}>
          <InfoBanner
            title="Student Identity Required Before Submission"
            message={`Please complete your student profile (${missingFields.join(', ')}) before submitting work.`}
          />
          <div style={{ marginTop: 'var(--space-2)' }}>
            <Link to="/student/portfolio">
              <Button variant="primary" size="sm">
                Complete My Student Identity
              </Button>
            </Link>
          </div>
        </div>
      )}

      {assignment && (
        <div style={{ marginBottom: 'var(--space-4)' }}>
          <Card
            title="Assignment Questions & Deadline"
            subtitle={`Maximum Marks: ${assignment.total_max_marks} • ${
              assignment.due_at
                ? `Due: ${new Date(assignment.due_at).toLocaleString()} (${assignment.due_timezone})`
                : 'No deadline'
            }`}
            footer={
              <div className="nm-actions" style={{ justifyContent: 'space-between' }}>
                <Badge variant={assignment.allow_late_submissions ? 'warning' : 'neutral'} size="sm">
                  {assignment.allow_late_submissions
                    ? 'Late submissions allowed (marked late)'
                    : 'Strict deadline (no late submissions)'}
                </Badge>
                {assignment.has_source_document && actor && assignmentId && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={async () => {
                      try {
                        const blob = await apiClient.fetchAssignmentSourcePdfBlob(
                          actor,
                          assignmentId
                        );
                        const url = URL.createObjectURL(blob);
                        window.open(url, '_blank', 'noopener,noreferrer');
                      } catch (err) {
                        setError(
                          err instanceof ApiError ? err.detail : 'Could not open assignment PDF.'
                        );
                      }
                    }}
                  >
                    Open Original Assignment PDF
                  </Button>
                )}
              </div>
            }
          >
            {assignment.description && (
              <p style={{ fontSize: 'var(--text-sm)', marginBottom: 'var(--space-3)' }}>
                {assignment.description}
              </p>
            )}
            <ol style={{ paddingLeft: 'var(--space-5)', fontSize: 'var(--text-sm)' }}>
              {assignment.questions.map((q) => (
                <li key={q.question_id} style={{ marginBottom: 'var(--space-2)' }}>
                  {q.prompt} <strong>({q.max_marks} marks)</strong>
                </li>
              ))}
            </ol>
          </Card>
        </div>
      )}

      {result ? (
        <Card title="Submission Received">
          <InfoBanner
            tone="success"
            title={result.submission.is_late ? 'Uploaded Successfully (Late Submission)' : 'Uploaded Successfully (On Time)'}
            message={`Submission ${result.submission.submission_id} has been recorded and sent to your teacher's review queue. Marks and feedback will appear once your teacher reviews and releases them.`}
          />
          {result.warnings.length > 0 && (
            <InfoBanner
              tone="warning"
              title="Processing Notes"
              message={result.warnings.join(' ')}
            />
          )}
          <div className="nm-actions">
            <Button variant="primary" onClick={() => navigate('/student/submissions')}>
              View My Submissions
            </Button>
          </div>
        </Card>
      ) : (
        <Card
          title="Upload Solution Document"
          subtitle="Accepted formats: PDF, PNG, JPEG (max 10 MB)."
        >
          <form onSubmit={(e) => void handleUpload(e)}>
            <div className="nm-input-group">
              <label className="nm-input__label" htmlFor="submission-file">
                Select File
              </label>
              <input
                id="submission-file"
                type="file"
                accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
                className="nm-input__field"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                required
              />
            </div>
            <div className="nm-actions">
              <Button type="submit" variant="primary" disabled={uploading || !file}>
                {uploading ? 'Uploading & Processing...' : 'Submit Assignment'}
              </Button>
            </div>
          </form>
        </Card>
      )}
    </div>
  );
}
