import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card, Input } from '../../components/ui';
import { ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';
import type { ClassroomInvitationPreviewResponse } from '../../types/api';

export default function JoinClassroomPage(): React.ReactElement {
  const { invitationCode } = useParams<{ invitationCode?: string }>();
  const { actor } = useDemoAuth();
  const navigate = useNavigate();

  const [codeInput, setCodeInput] = useState(invitationCode || '');
  const [preview, setPreview] = useState<ClassroomInvitationPreviewResponse | null>(null);
  const [loading, setLoading] = useState(Boolean(invitationCode));
  const [joining, setJoining] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [joinedMessage, setJoinedMessage] = useState<string | null>(null);

  const loadPreview = async (code: string) => {
    const cleaned = code.trim();
    if (!cleaned) return;
    setLoading(true);
    setError(null);
    setPreview(null);
    try {
      const data = await apiClient.previewClassroomInvitation(cleaned);
      setPreview(data);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : 'Classroom invitation code is invalid or unavailable.'
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (invitationCode) {
      setCodeInput(invitationCode);
      void loadPreview(invitationCode);
    }
  }, [invitationCode]);

  const handleLookup = (e: React.FormEvent) => {
    e.preventDefault();
    void loadPreview(codeInput);
  };

  const handleConfirmJoin = async () => {
    if (!actor || !preview) return;
    setJoining(true);
    setError(null);
    try {
      const res = await apiClient.joinClassroom(actor, preview.invitation_code);
      setJoinedMessage(
        `Enrolled in ${res.classroom.name}! Your permanent Classora Student ID is ${res.student_profile.student_code}.`
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to enroll in classroom.');
    } finally {
      setJoining(false);
    }
  };

  return (
    <div style={{ maxWidth: 'var(--container-narrow)', margin: '0 auto' }}>
      <div className="nm-page-header">
        <div>
          <h1>Join Classroom</h1>
          <p>Review the classroom invitation details and confirm enrollment.</p>
        </div>
      </div>

      {!invitationCode && (
        <Card title="Enter Invitation Code">
          <form onSubmit={handleLookup} className="nm-actions">
            <Input
              id="join-code-input"
              label="Classroom Invitation Code"
              placeholder="e.g. K7M9-P4X2-R8N3"
              value={codeInput}
              onChange={(e) => setCodeInput(e.target.value)}
              required
            />
            <Button type="submit" variant="primary" disabled={loading}>
              Look Up Classroom
            </Button>
          </form>
        </Card>
      )}

      {loading && <LoadingState message="Validating classroom invitation..." />}
      {error && <ErrorBanner message={error} />}
      {joinedMessage && (
        <Card title="Enrollment Confirmed">
          <InfoBanner tone="success" message={joinedMessage} />
          <Button variant="primary" onClick={() => navigate('/student')}>
            Go to Student Dashboard
          </Button>
        </Card>
      )}

      {preview && !joinedMessage && (
        <Card
          title={preview.classroom_name}
          subtitle={`${preview.subject} • ${preview.grade_level} • Teacher: ${preview.teacher_name}`}
        >
          {preview.description && (
            <p style={{ marginBottom: 'var(--space-4)', fontSize: 'var(--text-sm)' }}>
              {preview.description}
            </p>
          )}

          {!preview.is_active ? (
            <InfoBanner
              tone="warning"
              title="Classroom Inactive"
              message="This classroom is currently deactivated and is not accepting new enrollments."
            />
          ) : !actor || actor.role !== 'student' ? (
            <div>
              <InfoBanner
                tone="warning"
                title="Student Identity Required"
                message="Only authenticated students may enroll in a classroom. Select a Student identity on the Home page and return to this invitation link."
              />
              <Link to="/">
                <Button variant="primary">Select Student Identity</Button>
              </Link>
            </div>
          ) : (
            <div className="nm-actions">
              <Button
                variant="primary"
                disabled={joining}
                onClick={() => void handleConfirmJoin()}
              >
                {joining ? 'Enrolling...' : `Confirm Enrollment as ${actor.label}`}
              </Button>
              <Badge variant="default">Code: {preview.invitation_code}</Badge>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
