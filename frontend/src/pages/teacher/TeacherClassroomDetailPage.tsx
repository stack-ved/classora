import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card, Input } from '../../components/ui';
import {
  EmptyState,
  ErrorBanner,
  InfoBanner,
  LoadingState,
} from '../../components/common/StateBanner';
import { AssignmentStatusBadge } from '../../components/common/StatusBadge';
import type {
  AssignmentResponse,
  AssignmentStatus,
  ClassroomMemberResponse,
  ClassroomOverviewResponse,
  ClassroomResponse,
  TeacherStudentPreviewResponse,
} from '../../types/api';

export default function TeacherClassroomDetailPage(): React.ReactElement | null {
  const { classroomId } = useParams<{ classroomId: string }>();
  const { actor } = useDemoAuth();

  const [classroom, setClassroom] = useState<ClassroomResponse | null>(null);
  const [overview, setOverview] = useState<ClassroomOverviewResponse | null>(null);
  const [members, setMembers] = useState<ClassroomMemberResponse[]>([]);
  const [assignments, setAssignments] = useState<AssignmentResponse[]>([]);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Add Student by Student ID state
  const [lookupStudentId, setLookupStudentId] = useState('');
  const [lookupLoading, setLookupLoading] = useState(false);
  const [studentPreview, setStudentPreview] = useState<TeacherStudentPreviewResponse | null>(null);
  const [enrolling, setEnrolling] = useState(false);

  // Edit state
  const [editName, setEditName] = useState('');
  const [editSubject, setEditSubject] = useState('');
  const [editGrade, setEditGrade] = useState('');
  const [editDesc, setEditDesc] = useState('');
  const [saving, setSaving] = useState(false);

  const loadData = useCallback(
    async (queryStr?: string) => {
      if (!actor || !classroomId) return;
      setLoading(true);
      setError(null);
      try {
        const [cls, ov, roster, assignRes] = await Promise.all([
          apiClient.getClassroomDetails(actor, classroomId),
          apiClient.getClassroomOverview(actor, classroomId),
          apiClient.listClassroomMembers(actor, classroomId, queryStr),
          apiClient.listAssignments(actor, classroomId),
        ]);
        setClassroom(cls);
        setOverview(ov);
        setMembers(roster.items);
        setAssignments(assignRes.items);
        setEditName(cls.name);
        setEditSubject(cls.subject);
        setEditGrade(cls.grade_level);
        setEditDesc(cls.description);
      } catch (err) {
        setError(err instanceof ApiError ? err.detail : 'Failed to load classroom details.');
      } finally {
        setLoading(false);
      }
    },
    [actor, classroomId]
  );

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor || !classroomId) return;
    try {
      const roster = await apiClient.listClassroomMembers(actor, classroomId, search);
      setMembers(roster.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Search failed.');
    }
  };

  const handleLookupStudent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor || !lookupStudentId.trim()) return;
    setLookupLoading(true);
    setError(null);
    setNotice(null);
    setStudentPreview(null);
    try {
      const preview = await apiClient.lookupStudentById(actor, lookupStudentId.trim());
      setStudentPreview(preview);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : 'No student found matching that exact Student ID.'
      );
    } finally {
      setLookupLoading(false);
    }
  };

  const handleConfirmEnrollStudent = async () => {
    if (!actor || !classroomId || !studentPreview) return;
    const idToEnroll = studentPreview.public_student_id || studentPreview.student_code;
    setEnrolling(true);
    setError(null);
    setNotice(null);
    try {
      await apiClient.enrollStudentByTeacher(actor, classroomId, idToEnroll);
      setNotice(`${studentPreview.full_name} (${idToEnroll}) enrolled in classroom.`);
      setStudentPreview(null);
      setLookupStudentId('');
      await loadData();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : 'Failed to enroll student into classroom.'
      );
    } finally {
      setEnrolling(false);
    }
  };

  const handleSaveDetails = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor || !classroomId) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiClient.updateClassroom(actor, classroomId, {
        name: editName.trim(),
        subject: editSubject.trim(),
        grade_level: editGrade.trim(),
        description: editDesc.trim(),
      });
      setClassroom(updated);
      setNotice('Classroom details updated.');
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to update classroom.');
    } finally {
      setSaving(false);
    }
  };

  const handleRegenerate = async () => {
    if (!actor || !classroomId) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await apiClient.regenerateClassroomCode(actor, classroomId);
      setClassroom(updated);
      setNotice(`Generated new invitation code: ${updated.invitation_code}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Could not regenerate invitation code.');
    }
  };

  const handleAssignmentStatus = async (
    assignmentId: string,
    nextStatus: AssignmentStatus
  ) => {
    if (!actor) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await apiClient.updateAssignmentStatus(actor, assignmentId, nextStatus);
      setAssignments((prev) =>
        prev.map((a) => (a.assignment_id === assignmentId ? updated : a))
      );
      setNotice(
        nextStatus === 'open'
          ? 'Assignment published and enrolled students notified.'
          : `Assignment status updated to ${nextStatus}.`
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to update assignment status.');
    }
  };

  if (loading) return <LoadingState message="Loading classroom and student roster..." />;
  if (error && !classroom) return <ErrorBanner message={error} onRetry={() => void loadData()} />;
  if (!classroom) return null;

  const inviteUrl = `${window.location.origin}${classroom.invitation_path}`;

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>{classroom.name}</h1>
          <p>
            {classroom.subject} &bull; {classroom.grade_level} &bull; {classroom.student_count}{' '}
            enrolled student(s)
          </p>
        </div>
        <div className="nm-actions">
          <Badge variant={classroom.status === 'active' ? 'success' : 'neutral'}>
            {classroom.status === 'active' ? 'Active' : 'Inactive'}
          </Badge>
          <Link to="/teacher/classrooms">
            <Button variant="secondary" size="sm">Back to Classrooms</Button>
          </Link>
        </div>
      </div>

      {error && <ErrorBanner message={error} />}
      {notice && <InfoBanner tone="success" message={notice} />}

      {overview && (
        <div className="nm-grid nm-grid--3" style={{ marginBottom: 'var(--space-6)' }}>
          <Card>
            <div className="nm-stat-label">Enrolled / Published Assignments</div>
            <div className="nm-stat-value">
              {overview.total_enrolled_students} / {overview.total_published_assignments}
            </div>
          </Card>
          <Card>
            <div className="nm-stat-label">Submitted / Pending / Late</div>
            <div className="nm-stat-value">
              {overview.total_submissions} / {overview.pending_submissions} /{' '}
              {overview.late_submissions}
            </div>
          </Card>
          <Card>
            <div className="nm-stat-label">Awaiting Review / Reviewed / Released</div>
            <div className="nm-stat-value">
              {overview.awaiting_teacher_review} / {overview.reviewed_not_released} /{' '}
              {overview.released_results}
            </div>
          </Card>
        </div>
      )}

      <div className="nm-grid nm-grid--2" style={{ marginBottom: 'var(--space-6)' }}>
        <Card
          title="Invitation Link & Code"
          subtitle="Share this link with students so they can enroll with their permanent Classora Student ID."
        >
          <p style={{ fontSize: 'var(--text-sm)', marginBottom: 'var(--space-2)' }}>
            Code: <strong><code>{classroom.invitation_code}</code></strong>
          </p>
          <p
            style={{
              fontSize: 'var(--text-xs)',
              wordBreak: 'break-all',
              marginBottom: 'var(--space-4)',
            }}
          >
            URL: <code>{inviteUrl}</code>
          </p>
          <div className="nm-actions">
            <Button
              variant="primary"
              size="sm"
              onClick={() => {
                void navigator.clipboard?.writeText(inviteUrl);
                setNotice('Invitation link copied to clipboard.');
              }}
            >
              Copy Invitation Link
            </Button>
            <Button variant="secondary" size="sm" onClick={() => void handleRegenerate()}>
              Regenerate Code
            </Button>
          </div>
        </Card>

        <Card title="Edit Classroom Details">
          <form onSubmit={(e) => void handleSaveDetails(e)}>
            <Input
              id="edit-cls-name"
              label="Classroom Name"
              value={editName}
              onChange={(e) => setEditName(e.target.value)}
              required
            />
            <div className="nm-grid nm-grid--2">
              <Input
                id="edit-cls-subject"
                label="Subject"
                value={editSubject}
                onChange={(e) => setEditSubject(e.target.value)}
                required
              />
              <Input
                id="edit-cls-grade"
                label="Grade / Level"
                value={editGrade}
                onChange={(e) => setEditGrade(e.target.value)}
                required
              />
            </div>
            <div className="nm-input-group">
              <label className="nm-input__label" htmlFor="edit-cls-desc">
                Description
              </label>
              <textarea
                id="edit-cls-desc"
                className="nm-textarea"
                rows={2}
                value={editDesc}
                onChange={(e) => setEditDesc(e.target.value)}
              />
            </div>
            <Button type="submit" variant="primary" size="sm" disabled={saving}>
              {saving ? 'Saving...' : 'Save Changes'}
            </Button>
          </form>
        </Card>
      </div>

      <div style={{ marginBottom: 'var(--space-6)' }}>
        <Card
          title="Classroom Assignments"
          subtitle="Create PDF or manual assignments scoped to this classroom and notify enrolled students upon publication."
          footer={
            <Link to={`/teacher/assignments/new?classroomId=${classroom.classroom_id}`}>
              <Button variant="primary" size="sm">
                + Create Assignment for Classroom
              </Button>
            </Link>
          }
        >
          {assignments.length === 0 ? (
            <p style={{ fontSize: 'var(--text-sm)' }}>
              No assignments created for this classroom yet.
            </p>
          ) : (
            <div className="nm-table-wrap">
              <table className="nm-table">
                <thead>
                  <tr>
                    <th>Title</th>
                    <th>Max Marks</th>
                    <th>Deadline</th>
                    <th>Submitted / Pending</th>
                    <th>Status</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {assignments.map((a) => {
                    const stats = overview?.assignments.find(
                      (item) => item.assignment_id === a.assignment_id
                    );
                    return (
                      <tr key={a.assignment_id}>
                        <td><strong>{a.title}</strong></td>
                        <td>{a.total_max_marks}</td>
                        <td>
                          {a.due_at ? new Date(a.due_at).toLocaleString() : 'No deadline'}
                        </td>
                        <td>
                          {stats
                            ? `${stats.submitted_count} / ${stats.pending_count} (Late: ${stats.late_count})`
                            : '—'}
                        </td>
                        <td><AssignmentStatusBadge status={a.status} /></td>
                        <td>
                          <div className="nm-actions">
                            <Link to={`/teacher/assignments/${a.assignment_id}/tracking`}>
                              <Button size="sm" variant="outline">Track</Button>
                            </Link>
                            {a.status === 'draft' && (
                              <Button
                                size="sm"
                                variant="primary"
                                onClick={() => void handleAssignmentStatus(a.assignment_id, 'open')}
                              >
                                Publish
                              </Button>
                            )}
                            {a.status === 'open' && (
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => void handleAssignmentStatus(a.assignment_id, 'closed')}
                              >
                                Close
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      <div style={{ marginBottom: 'var(--space-6)' }}>
        <Card
          title="Add Student by Student ID"
          subtitle="Enter a student's Classora Student ID (e.g. CLS-7K9M2Q8X) to preview and enroll them into this classroom."
        >
          <form
            onSubmit={(e) => void handleLookupStudent(e)}
            className="nm-actions"
            style={{ marginBottom: studentPreview ? 'var(--space-4)' : 0 }}
          >
            <input
              type="text"
              className="nm-input__field"
              style={{ maxWidth: '280px', textTransform: 'uppercase' }}
              placeholder="CLS-XXXXXXXX"
              value={lookupStudentId}
              onChange={(e) => setLookupStudentId(e.target.value)}
              required
            />
            <Button type="submit" variant="primary" size="sm" disabled={lookupLoading}>
              {lookupLoading ? 'Searching...' : 'Search Student'}
            </Button>
          </form>

          {studentPreview && (
            <div
              style={{
                padding: 'var(--space-4)',
                borderRadius: 'var(--radius-md)',
                border: '1px solid var(--color-border)',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: 'var(--space-4)',
                flexWrap: 'wrap',
              }}
            >
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)', flexWrap: 'wrap' }}>
                  <strong>{studentPreview.full_name}</strong>
                  <code>{studentPreview.public_student_id || studentPreview.student_code}</code>
                  <Badge variant={studentPreview.guardian_verified ? 'success' : 'warning'} size="sm">
                    {studentPreview.guardian_verified ? 'Guardian Verified' : 'Guardian Unverified'}
                  </Badge>
                  <Badge variant={studentPreview.is_profile_complete ? 'success' : 'warning'} size="sm">
                    {studentPreview.is_profile_complete ? 'Profile Complete' : 'Profile Incomplete'}
                  </Badge>
                </div>
                <div style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-muted)', marginTop: '4px' }}>
                  Roll: {studentPreview.roll_number || 'Unset'} • School: {studentPreview.institution} •{' '}
                  {studentPreview.academic_level || studentPreview.class_name || 'Class unset'} ({studentPreview.academic_year})
                </div>
              </div>
              <Button
                variant="primary"
                size="sm"
                disabled={enrolling || !studentPreview.can_be_enrolled}
                onClick={() => void handleConfirmEnrollStudent()}
              >
                {enrolling ? 'Enrolling...' : 'Confirm & Add Student'}
              </Button>
            </div>
          )}
        </Card>
      </div>

      <Card
        title="Enrolled Student Roster"
        subtitle="Search enrolled students by name or permanent Classora student ID (e.g. NYM-2026-000001)."
      >
        <form
          onSubmit={(e) => void handleSearch(e)}
          className="nm-actions"
          style={{ marginBottom: 'var(--space-4)' }}
        >
          <input
            type="search"
            className="nm-input__field"
            style={{ maxWidth: '340px' }}
            placeholder="Search by student name or NYM ID..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <Button type="submit" variant="secondary" size="sm">
            Search
          </Button>
          {search && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => {
                setSearch('');
                void loadData('');
              }}
            >
              Clear
            </Button>
          )}
        </form>

        {members.length === 0 ? (
          <EmptyState
            title="No Enrolled Students"
            description="Share the classroom invitation link above so students can enroll."
          />
        ) : (
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Student Name</th>
                  <th>Roll No.</th>
                  <th>Classora Student ID</th>
                  <th>Enrolled Date</th>
                  <th>Status</th>
                  <th>Records</th>
                </tr>
              </thead>
              <tbody>
                {members.map((m) => (
                  <tr key={m.membership_id}>
                    <td><strong>{m.student_name}</strong></td>
                    <td>{m.roll_number || 'Unset'}</td>
                    <td><code>{m.student_code}</code></td>
                    <td>{new Date(m.enrolled_at).toLocaleDateString()}</td>
                    <td>
                      <Badge variant={m.status === 'active' ? 'success' : 'neutral'}>
                        {m.status}
                      </Badge>
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: 'var(--space-2)' }}>
                        <Link to={`/teacher/students/${m.student_profile_id}/portfolio`}>
                          <Button size="sm" variant="primary">Portfolio &amp; Report</Button>
                        </Link>
                        <Link to={`/teacher/students/${m.student_profile_id}/progress`}>
                          <Button size="sm" variant="secondary">History</Button>
                        </Link>
                      </div>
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
