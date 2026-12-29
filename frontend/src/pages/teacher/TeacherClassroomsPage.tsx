import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card, Input } from '../../components/ui';
import {
  EmptyState,
  ErrorBanner,
  InfoBanner,
  LoadingState,
} from '../../components/common/StateBanner';
import type { ClassroomResponse } from '../../types/api';

export default function TeacherClassroomsPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const [classrooms, setClassrooms] = useState<ClassroomResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  // Create classroom form
  const [name, setName] = useState('');
  const [subject, setSubject] = useState('Mathematics');
  const [gradeLevel, setGradeLevel] = useState('Grade 9');
  const [description, setDescription] = useState('');
  const [creating, setCreating] = useState(false);

  const loadClassrooms = useCallback(async () => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.listTeacherClassrooms(actor);
      setClassrooms(res.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load classrooms.');
    } finally {
      setLoading(false);
    }
  }, [actor]);

  useEffect(() => {
    void loadClassrooms();
  }, [loadClassrooms]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor || !name.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const created = await apiClient.createClassroom(actor, {
        name: name.trim(),
        subject: subject.trim(),
        grade_level: gradeLevel.trim(),
        description: description.trim(),
      });
      setClassrooms((prev) => [created, ...prev]);
      setName('');
      setDescription('');
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to create classroom.');
    } finally {
      setCreating(false);
    }
  };

  const handleCopyInvite = async (cls: ClassroomResponse) => {
    const fullUrl = `${window.location.origin}${cls.invitation_path}`;
    try {
      await navigator.clipboard.writeText(fullUrl);
      setCopiedId(cls.classroom_id);
      setTimeout(() => setCopiedId((prev) => (prev === cls.classroom_id ? null : prev)), 2500);
    } catch {
      setCopiedId(cls.classroom_id);
    }
  };

  const handleToggleStatus = async (cls: ClassroomResponse) => {
    if (!actor) return;
    setError(null);
    const nextStatus = cls.status === 'active' ? 'inactive' : 'active';
    try {
      const updated = await apiClient.updateClassroomStatus(actor, cls.classroom_id, nextStatus);
      setClassrooms((prev) =>
        prev.map((item) => (item.classroom_id === cls.classroom_id ? updated : item))
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to update classroom status.');
    }
  };

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>Classrooms</h1>
          <p>
            Create classrooms, share enrollment links or codes, and manage your student rosters.
          </p>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadClassrooms()} />}

      <Card
        title="Create New Classroom"
        subtitle="A unique, unpredictable enrollment code and link are generated automatically."
      >
        <form onSubmit={(e) => void handleCreate(e)}>
          <div className="nm-grid nm-grid--3">
            <Input
              id="cls-name"
              label="Classroom Name"
              placeholder="e.g. Algebra Section A"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />
            <Input
              id="cls-subject"
              label="Subject"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              required
            />
            <Input
              id="cls-grade"
              label="Grade / Level"
              value={gradeLevel}
              onChange={(e) => setGradeLevel(e.target.value)}
              required
            />
          </div>
          <div className="nm-input-group">
            <label className="nm-input__label" htmlFor="cls-desc">
              Description (Optional)
            </label>
            <textarea
              id="cls-desc"
              className="nm-textarea"
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Optional notes for students joining this classroom."
            />
          </div>
          <Button type="submit" variant="primary" disabled={creating}>
            {creating ? 'Creating...' : 'Create Classroom'}
          </Button>
        </form>
      </Card>

      <div style={{ marginTop: 'var(--space-6)' }}>
        {loading ? (
          <LoadingState message="Loading your classrooms..." />
        ) : classrooms.length === 0 ? (
          <EmptyState
            title="No Classrooms Yet"
            description="Create a classroom above to generate an invitation link for your students."
          />
        ) : (
          <div className="nm-grid nm-grid--2">
            {classrooms.map((cls) => (
              <Card
                key={cls.classroom_id}
                title={cls.name}
                subtitle={`${cls.subject} • ${cls.grade_level} • ${cls.student_count} student(s)`}
                footer={
                  <div className="nm-actions" style={{ justifyContent: 'space-between' }}>
                    <Badge variant={cls.status === 'active' ? 'success' : 'neutral'}>
                      {cls.status === 'active' ? 'Active' : 'Inactive'}
                    </Badge>
                    <div className="nm-actions">
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => void handleCopyInvite(cls)}
                      >
                        {copiedId === cls.classroom_id ? 'Link Copied' : 'Copy Invite Link'}
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => void handleToggleStatus(cls)}
                      >
                        {cls.status === 'active' ? 'Deactivate' : 'Activate'}
                      </Button>
                      <Link to={`/teacher/classrooms/${cls.classroom_id}`}>
                        <Button size="sm" variant="primary">
                          Roster &amp; Details
                        </Button>
                      </Link>
                    </div>
                  </div>
                }
              >
                {cls.description && (
                  <p style={{ fontSize: 'var(--text-sm)', marginBottom: 'var(--space-3)' }}>
                    {cls.description}
                  </p>
                )}
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                  Invite Code: <strong><code>{cls.invitation_code}</code></strong>
                  <br />
                  Link: <code>{cls.invitation_path}</code>
                </div>
                {copiedId === cls.classroom_id && (
                  <div style={{ marginTop: 'var(--space-2)' }}>
                    <InfoBanner
                      tone="success"
                      message={`Share ${window.location.origin}${cls.invitation_path} with students.`}
                    />
                  </div>
                )}
              </Card>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
