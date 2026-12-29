import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card } from '../../components/ui';
import { EmptyState, ErrorBanner, LoadingState } from '../../components/common/StateBanner';
import type {
  AssignmentResponse,
  StudentClassroomSummaryResponse,
  StudentNotificationResponse,
  StudentProfileResponse,
  StudentResultResponse,
  StudentSelfProgressResponse,
  SubmissionStudentResponse,
} from '../../types/api';

export default function StudentDashboardPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const navigate = useNavigate();

  const [profile, setProfile] = useState<StudentProfileResponse | null>(null);
  const [classrooms, setClassrooms] = useState<StudentClassroomSummaryResponse[]>([]);
  const [assignments, setAssignments] = useState<AssignmentResponse[]>([]);
  const [submissions, setSubmissions] = useState<SubmissionStudentResponse[]>([]);
  const [results, setResults] = useState<StudentResultResponse[]>([]);
  const [progress, setProgress] = useState<StudentSelfProgressResponse | null>(null);
  const [notifications, setNotifications] = useState<StudentNotificationResponse[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [joinCode, setJoinCode] = useState('');
  const [copiedId, setCopiedId] = useState(false);
  const [photoSrc, setPhotoSrc] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const [clsRes, assignRes, subRes, resRes, notifRes, progRes] = await Promise.all([
        apiClient.listMyClassrooms(actor),
        apiClient.listAssignments(actor),
        apiClient.listMySubmissions(actor),
        apiClient.listMyResults(actor),
        apiClient.listMyNotifications(actor),
        apiClient.getMyStudentProgress(actor),
      ]);
      setProfile(clsRes.student_profile);
      if (clsRes.student_profile.has_uploaded_photo) {
        apiClient
          .fetchStudentPhotoBlob(actor, clsRes.student_profile.profile_id)
          .then((blob) => setPhotoSrc(URL.createObjectURL(blob)))
          .catch(() => setPhotoSrc(clsRes.student_profile.photo_url || null));
      } else {
        setPhotoSrc(clsRes.student_profile.photo_url || null);
      }
      setClassrooms(clsRes.items);
      setAssignments(assignRes.items);
      setSubmissions(subRes.items);
      setResults(resRes.items);
      setNotifications(notifRes.items);
      setUnreadCount(notifRes.unread_count);
      setProgress(progRes);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load student dashboard.');
    } finally {
      setLoading(false);
    }
  }, [actor]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleQuickJoin = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = joinCode.trim();
    if (!cleaned) return;
    navigate(`/join-class/${encodeURIComponent(cleaned)}`);
  };

  const handleMarkRead = async (notificationId: string) => {
    if (!actor) return;
    try {
      const updated = await apiClient.markNotificationRead(actor, notificationId);
      setNotifications((prev) =>
        prev.map((n) => (n.notification_id === notificationId ? updated : n))
      );
      setUnreadCount((prev) => Math.max(0, prev - 1));
    } catch {
      // Ignore transient UI error
    }
  };

  if (loading) return <LoadingState message="Loading student dashboard..." />;
  if (error) return <ErrorBanner message={error} onRetry={() => void loadData()} />;

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>My Learning</h1>
          <p>See your upcoming assignments, submitted work, and feedback from teachers.</p>
        </div>
        <div className="nm-actions">
          <Link to="/student/portfolio">
            <Button variant="secondary">My Progress &amp; Portfolio</Button>
          </Link>
          <Link to="/student/assignments">
            <Button variant="primary">Upcoming Assignments</Button>
          </Link>
          <Link to="/student/results">
            <Button variant="secondary">Feedback from Teachers</Button>
          </Link>
        </div>
      </div>

      {profile && (
        <div style={{ marginBottom: 'var(--space-6)' }}>
          <Card>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 'var(--space-4)',
                flexWrap: 'wrap',
              }}
            >
              {photoSrc ? (
                <img
                  src={photoSrc}
                  alt={profile.full_name || profile.display_name}
                  style={{
                    width: '60px',
                    height: '60px',
                    borderRadius: '50%',
                    objectFit: 'cover',
                    border: '2px solid var(--color-border)',
                  }}
                />
              ) : (
                <div
                  style={{
                    width: '60px',
                    height: '60px',
                    borderRadius: '50%',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    background: 'var(--color-primary-subtle)',
                    fontWeight: 700,
                    fontSize: '1.2rem',
                  }}
                >
                  {(profile.full_name || profile.display_name || 'S').slice(0, 1).toUpperCase()}
                </div>
              )}

              <div style={{ flex: 1, minWidth: '220px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)', flexWrap: 'wrap' }}>
                  <strong style={{ fontSize: 'var(--text-lg)' }}>
                    {profile.full_name || profile.display_name}
                  </strong>
                  <Badge
                    variant={
                      profile.guardian_verification_status === 'guardian_verified'
                        ? 'success'
                        : 'warning'
                    }
                    size="sm"
                  >
                    {profile.guardian_verification_status === 'guardian_verified'
                      ? 'Guardian Verified'
                      : 'Verification Pending'}
                  </Badge>
                  <Badge variant={profile.is_identity_complete ? 'success' : 'warning'} size="sm">
                    {profile.is_identity_complete ? 'Profile Complete' : 'Profile Incomplete'}
                  </Badge>
                </div>
                <div
                  style={{
                    display: 'flex',
                    gap: 'var(--space-4)',
                    flexWrap: 'wrap',
                    fontSize: 'var(--text-sm)',
                    color: 'var(--color-text-muted)',
                    marginTop: '4px',
                  }}
                >
                  <span>Roll No: <strong>{profile.roll_number || 'Not set'}</strong></span>
                  <span>School: <strong>{profile.institution || 'Not set'}</strong></span>
                  <span>Level: <strong>{profile.academic_level || profile.class_name || 'Not set'}</strong></span>
                </div>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)', flexWrap: 'wrap' }}>
                <div style={{ textAlign: 'right' }}>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                    Share Student ID with Teacher
                  </div>
                  <code style={{ fontSize: 'var(--text-base)', fontWeight: 700 }}>
                    {profile.public_student_id || profile.student_code}
                  </code>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    const idStr = profile.public_student_id || profile.student_code;
                    void navigator.clipboard?.writeText(idStr);
                    setCopiedId(true);
                    window.setTimeout(() => setCopiedId(false), 2000);
                  }}
                >
                  {copiedId ? 'Copied!' : 'Copy ID'}
                </Button>
                {!profile.is_identity_complete && (
                  <Link to="/student/portfolio">
                    <Button size="sm" variant="primary">
                      Complete Profile
                    </Button>
                  </Link>
                )}
              </div>
            </div>
          </Card>
        </div>
      )}

      <div className="nm-grid nm-grid--3" style={{ marginBottom: 'var(--space-6)' }}>
        <Card>
          <div className="nm-stat-label">Classrooms / Available</div>
          <div className="nm-stat-value">
            {progress?.enrolled_classrooms ?? classrooms.length} /{' '}
            {progress?.available_assignments ?? assignments.length}
          </div>
        </Card>
        <Card>
          <div className="nm-stat-label">Submitted / Pending / Late</div>
          <div className="nm-stat-value">
            {progress?.submitted_assignments ?? submissions.length} /{' '}
            {progress?.pending_assignments ?? 0} / {progress?.late_submissions ?? 0}
          </div>
        </Card>
        <Card>
          <div className="nm-stat-label">Awaiting Review / Released</div>
          <div className="nm-stat-value">
            {progress?.awaiting_teacher_review ?? 0} /{' '}
            {progress?.released_results ?? results.length}
          </div>
        </Card>
      </div>

      <div style={{ marginBottom: 'var(--space-6)' }}>
        <Card
          title={`Notifications (${unreadCount} unread)`}
          subtitle="In-app assignment alerts for classrooms you have joined."
        >
          {notifications.length === 0 ? (
            <p style={{ fontSize: 'var(--text-sm)' }}>No assignment notifications yet.</p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
              {notifications.map((n) => (
                <div
                  key={n.notification_id}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: 'var(--space-2)',
                    padding: 'var(--space-3)',
                    border: '1px solid var(--color-border)',
                    borderRadius: 'var(--radius-md)',
                    backgroundColor: n.is_read
                      ? 'var(--color-surface)'
                      : 'var(--color-teal-subtle)',
                  }}
                >
                  <div>
                    <div className="nm-actions" style={{ marginBottom: '2px' }}>
                      <strong>{n.assignment_title}</strong>
                      <Badge variant={n.is_read ? 'neutral' : 'default'} size="sm">
                        {n.is_read ? 'Read' : 'Unread'}
                      </Badge>
                    </div>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                      {n.classroom_name} &bull;{' '}
                      {n.due_at
                        ? `Due ${new Date(n.due_at).toLocaleString()}`
                        : 'No deadline'}
                    </div>
                  </div>
                  <div className="nm-actions">
                    <Link to={n.link_path}>
                      <Button size="sm" variant="primary">Open Assignment</Button>
                    </Link>
                    {!n.is_read && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => void handleMarkRead(n.notification_id)}
                      >
                        Mark Read
                      </Button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Card
        title="My Classrooms"
        subtitle={`Submissions tracked: ${submissions.length} • Join another classroom with an invitation code or link.`}
      >
        <form
          onSubmit={handleQuickJoin}
          className="nm-actions"
          style={{ marginBottom: 'var(--space-4)' }}
        >
          <input
            type="text"
            className="nm-input__field"
            style={{ maxWidth: '280px' }}
            placeholder="Enter invitation code (e.g. K7M9-P4X2-R8N3)"
            value={joinCode}
            onChange={(e) => setJoinCode(e.target.value)}
          />
          <Button type="submit" variant="primary" size="sm">
            Join Classroom
          </Button>
        </form>

        {classrooms.length === 0 ? (
          <EmptyState
            title="No Classrooms Joined Yet"
            description="Open a teacher's invitation link or enter a classroom code above to enroll."
          />
        ) : (
          <div className="nm-grid nm-grid--2">
            {classrooms.map((cls) => (
              <Card
                key={cls.classroom_id}
                title={cls.name}
                subtitle={`${cls.subject} • ${cls.grade_level} • Teacher: ${cls.teacher_name}`}
              >
                {cls.description && (
                  <p style={{ fontSize: 'var(--text-sm)', marginBottom: 'var(--space-2)' }}>
                    {cls.description}
                  </p>
                )}
                <div className="nm-actions">
                  <Badge variant={cls.status === 'active' ? 'success' : 'neutral'} size="sm">
                    {cls.status}
                  </Badge>
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                    Enrolled {new Date(cls.enrolled_at).toLocaleDateString()}
                  </span>
                </div>
              </Card>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
