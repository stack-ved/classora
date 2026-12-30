import React, { useCallback, useEffect, useState } from 'react';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { useLanguage } from '../../context/LanguageContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card } from '../../components/ui';
import { ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';

type GuardianTab = 'overview' | 'assignments' | 'feedback' | 'notifications' | 'linking';

export default function GuardianDashboardPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const { lang, setLang, t } = useLanguage();

  const [tab, setTab] = useState<GuardianTab>('overview');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [profile, setProfile] = useState<{
    full_name: string;
    phone_masked: string | null;
    preferred_language: 'en' | 'ne';
    account_status: 'pending' | 'verified' | 'rejected' | 'suspended';
  } | null>(null);

  const [students, setStudents] = useState<
    {
      relationship_id: string;
      relationship_label: string;
      student_profile_id: string;
      public_student_id: string | null;
      student_name: string;
      class_name: string | null;
      section: string | null;
      institution: string | null;
    }[]
  >([]);
  const [selectedStudentId, setSelectedStudentId] = useState<string>('');
  const [requests, setRequests] = useState<
    {
      request_id: string;
      student_identifier_input: string;
      student_name_input: string;
      relationship_label: string;
      status: 'pending' | 'verified' | 'rejected' | 'suspended';
      created_at: string;
      admin_decision_note: string;
    }[]
  >([]);

  const [dashboard, setDashboard] = useState<Awaited<
    ReturnType<typeof apiClient.getGuardianStudentDashboard>
  > | null>(null);

  // Link request form
  const [studentIdentifier, setStudentIdentifier] = useState('');
  const [studentName, setStudentName] = useState('');
  const [relationship, setRelationship] = useState('Parent');
  const [verificationNote, setVerificationNote] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const loadBase = useCallback(async () => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const [prof, stuRes, reqRes] = await Promise.all([
        apiClient.getGuardianProfile(actor),
        apiClient.listGuardianVerifiedStudents(actor),
        apiClient.listGuardianLinkRequests(actor),
      ]);
      setProfile(prof);
      setStudents(stuRes.items);
      setRequests(reqRes.items);
      if (stuRes.items.length > 0) {
        const firstId = stuRes.items[0]?.student_profile_id ?? '';
        setSelectedStudentId((prev) =>
          stuRes.items.some((s) => s.student_profile_id === prev) ? prev : firstId
        );
      } else {
        setSelectedStudentId('');
        setDashboard(null);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Unable to load Guardian Portal.');
    } finally {
      setLoading(false);
    }
  }, [actor]);

  useEffect(() => {
    void loadBase();
  }, [loadBase]);

  useEffect(() => {
    if (!actor || !selectedStudentId) return;
    apiClient
      .getGuardianStudentDashboard(actor, selectedStudentId)
      .then((res) => setDashboard(res))
      .catch((err) => {
        setDashboard(null);
        setError(err instanceof ApiError ? err.detail : 'Unable to load student progress.');
      });
  }, [actor, selectedStudentId]);

  const handleLinkSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor || !studentIdentifier.trim() || !studentName.trim()) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      await apiClient.createGuardianLinkRequest(actor, {
        student_identifier_input: studentIdentifier.trim(),
        student_name_input: studentName.trim(),
        relationship_label: relationship.trim() || 'Parent',
        verification_note: verificationNote.trim(),
      });
      setStudentIdentifier('');
      setStudentName('');
      setVerificationNote('');
      setNotice(
        lang === 'ne'
          ? 'विद्यार्थी जोड्न अनुरोध पठाइयो। विद्यालय प्रशासकको स्वीकृति पछि विवरण खुल्नेछ।'
          : 'Student linking request submitted. Access will unlock once the school administrator verifies your relationship.'
      );
      await loadBase();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Could not submit linking request.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleSaveLanguage = async (nextLang: 'en' | 'ne') => {
    setLang(nextLang);
    if (!actor || !profile) return;
    try {
      await apiClient.updateGuardianProfile(actor, {
        full_name: profile.full_name,
        phone_masked: profile.phone_masked,
        preferred_language: nextLang,
      });
    } catch {
      // Language preference still persists locally
    }
  };

  if (loading && !profile) {
    return <LoadingState message="Loading Guardian Portal..." />;
  }

  const statusVariant = (s: string) =>
    s === 'verified' ? 'success' : s === 'pending' ? 'warning' : 'error';

  return (
    <div style={{ display: 'grid', gap: 'var(--space-5)' }}>
      <div className="nm-page-header">
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.25rem' }}>
            <h1 style={{ margin: 0 }}>{t('guardian.title', 'Guardian Portal')}</h1>
            {profile && (
              <Badge variant={statusVariant(profile.account_status)} size="sm">
                {profile.account_status.toUpperCase()}
              </Badge>
            )}
          </div>
          <p style={{ margin: 0 }}>{t('guardian.subtitle')}</p>
        </div>

        <div className="nm-actions" style={{ flexWrap: 'wrap' }}>
          <Button
            size="sm"
            variant={lang === 'en' ? 'primary' : 'secondary'}
            onClick={() => void handleSaveLanguage('en')}
          >
            English
          </Button>
          <Button
            size="sm"
            variant={lang === 'ne' ? 'primary' : 'secondary'}
            onClick={() => void handleSaveLanguage('ne')}
          >
            नेपाली
          </Button>
          <Button size="sm" variant="secondary" onClick={() => setTab('linking')}>
            + {t('guardian.requestLink', 'Request Student Link')}
          </Button>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadBase()} />}
      {notice && <InfoBanner title="Update" message={notice} />}

      {profile && profile.account_status !== 'verified' && (
        <InfoBanner
          title={lang === 'ne' ? 'अभिभावक प्रमाणीकरण आवश्यक' : 'School Verification Required'}
          message={t('guardian.pendingNotice')}
        />
      )}

      {/* Multi-student selector for verified guardians */}
      {students.length > 0 && (
        <Card
          title={lang === 'ne' ? 'प्रमाणित विद्यार्थी छान्नुहोस्' : 'Linked Verified Students'}
          subtitle={
            lang === 'ne'
              ? 'शिक्षकले स्वीकृत र प्रकाशित गरेको विवरण मात्र देखाइन्छ।'
              : 'Only school-verified students and teacher-published feedback are shown.'
          }
        >
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            {students.map((st) => (
              <Button
                key={st.student_profile_id}
                size="sm"
                variant={selectedStudentId === st.student_profile_id ? 'primary' : 'secondary'}
                onClick={() => setSelectedStudentId(st.student_profile_id)}
              >
                {st.student_name} {st.class_name ? `(${st.class_name})` : ''}
              </Button>
            ))}
          </div>
        </Card>
      )}

      {/* Portal Section Tabs */}
      <div className="nm-actions" style={{ flexWrap: 'wrap' }}>
        <Button size="sm" variant={tab === 'overview' ? 'primary' : 'secondary'} onClick={() => setTab('overview')}>
          {lang === 'ne' ? 'विद्यार्थी विवरण' : 'Student Overview'}
        </Button>
        <Button size="sm" variant={tab === 'assignments' ? 'primary' : 'secondary'} onClick={() => setTab('assignments')}>
          {lang === 'ne' ? 'गृहकार्य ट्र्याकिङ' : 'Assignment Tracking'}
        </Button>
        <Button size="sm" variant={tab === 'feedback' ? 'primary' : 'secondary'} onClick={() => setTab('feedback')}>
          {lang === 'ne' ? 'शिक्षक प्रतिक्रिया' : 'Published Teacher Feedback'}
        </Button>
        <Button size="sm" variant={tab === 'notifications' ? 'primary' : 'secondary'} onClick={() => setTab('notifications')}>
          {lang === 'ne' ? 'सूचना र घोषणाहरू' : 'Notifications & Announcements'}
        </Button>
        <Button size="sm" variant={tab === 'linking' ? 'primary' : 'secondary'} onClick={() => setTab('linking')}>
          {lang === 'ne' ? 'विद्यार्थी जोड्नुहोस्' : `Linking Requests (${requests.length})`}
        </Button>
      </div>

      {/* Overview Tab */}
      {tab === 'overview' && dashboard && (
        <>
          <div className="ud-grid-4">
            <Card>
              <div className="ud-kpi-label">{lang === 'ne' ? 'विद्यार्थी' : 'Student'}</div>
              <div className="ud-kpi-value" style={{ fontSize: '1.2rem' }}>{dashboard.student.student_name}</div>
              <div className="nm-muted" style={{ fontSize: '0.82rem' }}>
                {dashboard.student.class_name} {dashboard.student.section} &middot; {dashboard.student.institution}
              </div>
            </Card>
            <Card>
              <div className="ud-kpi-label">{lang === 'ne' ? 'हाजिरी' : 'Attendance'}</div>
              <div className="ud-kpi-value">{dashboard.attendance.attendance_percentage}%</div>
              <div className="nm-muted" style={{ fontSize: '0.82rem' }}>
                {dashboard.attendance.present_days} / {dashboard.attendance.total_days} days
              </div>
            </Card>
            <Card>
              <div className="ud-kpi-label">{lang === 'ne' ? 'पूरा गृहकार्य' : 'Completed Work'}</div>
              <div className="ud-kpi-value">
                {dashboard.academic_summary.completed_assignments} / {dashboard.academic_summary.total_assignments}
              </div>
              <div className="nm-muted" style={{ fontSize: '0.82rem' }}>
                {dashboard.academic_summary.missing_assignments} missing &middot; {dashboard.academic_summary.pending_assignments} pending
              </div>
            </Card>
            <Card>
              <div className="ud-kpi-label">{lang === 'ne' ? 'औसत अंक' : 'Published Average'}</div>
              <div className="ud-kpi-value">
                {dashboard.academic_summary.average_percentage !== null
                  ? `${dashboard.academic_summary.average_percentage}%`
                  : '—'}
              </div>
              <div className="nm-muted" style={{ fontSize: '0.82rem' }}>
                {dashboard.academic_summary.published_reports_count} published report(s)
              </div>
            </Card>
          </div>
        </>
      )}

      {tab === 'overview' && !dashboard && (
        <Card
          title={lang === 'ne' ? 'अहिलेसम्म प्रमाणित विद्यार्थी जोडिएको छैन' : 'No Verified Student Linked Yet'}
          subtitle="Submit a secure student linking request and wait for school administrator approval."
        >
          <Button variant="primary" size="sm" onClick={() => setTab('linking')}>
            {t('guardian.requestLink', 'Request Student Link')}
          </Button>
        </Card>
      )}

      {/* Assignments Tab */}
      {tab === 'assignments' && dashboard && (
        <Card title={lang === 'ne' ? 'गृहकार्यको स्थिति' : 'Assignment Tracking'} subtitle="Deadlines, submission dates, and teacher review status.">
          {dashboard.assignments.length === 0 ? (
            <p className="nm-muted" style={{ margin: 0 }}>No assignments assigned yet.</p>
          ) : (
            <div className="nm-table-wrap">
              <table className="nm-table">
                <thead>
                  <tr>
                    <th>Assignment</th>
                    <th>Subject</th>
                    <th>Deadline</th>
                    <th>Submitted</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {dashboard.assignments.map((a) => (
                    <tr key={a.assignment_id}>
                      <td><strong>{a.title}</strong></td>
                      <td>{a.subject}</td>
                      <td>{a.due_at ? a.due_at.slice(0, 10) : 'No deadline'}</td>
                      <td>{a.submitted_at ? a.submitted_at.slice(0, 10) : '—'}</td>
                      <td>
                        <Badge
                          variant={
                            a.tracking_state === 'published'
                              ? 'success'
                              : a.tracking_state === 'missing'
                                ? 'error'
                                : 'warning'
                          }
                          size="sm"
                        >
                          {a.evaluation_status}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {/* Published Teacher Feedback Tab */}
      {tab === 'feedback' && dashboard && (
        <div style={{ display: 'grid', gap: '1rem' }}>
          {dashboard.published_feedback.length === 0 ? (
            <Card title="No Published Teacher Feedback Yet" subtitle="Draft AI evaluations are never shown until approved and published by the teacher.">
              <p className="nm-muted" style={{ margin: 0 }}>
                Published marks, teacher comments, and question-level corrections will appear here automatically.
              </p>
            </Card>
          ) : (
            dashboard.published_feedback.map((fb) => (
              <Card
                key={fb.submission_id}
                title={`${fb.assignment_title} — ${fb.total_marks}/${fb.max_marks} (${fb.percentage}%)`}
                subtitle={`${fb.subject} · Published ${fb.released_at.slice(0, 10)}`}
              >
                <p style={{ margin: '0 0 0.75rem' }}>
                  <strong>Teacher Comment:</strong> {fb.teacher_feedback}
                </p>
                {fb.strengths.length > 0 && (
                  <p style={{ margin: '0 0 0.5rem', fontSize: '0.88rem' }}>
                    <strong>Strengths:</strong> {fb.strengths.join(', ')}
                  </p>
                )}
                {fb.improvements.length > 0 && (
                  <p style={{ margin: '0 0 0.5rem', fontSize: '0.88rem' }}>
                    <strong>Suggestions for Improvement:</strong> {fb.improvements.join(', ')}
                  </p>
                )}
              </Card>
            ))
          )}
        </div>
      )}

      {/* Notifications & Announcements Tab */}
      {tab === 'notifications' && dashboard && (
        <div className="ud-grid-2">
          <Card title="School Announcements" subtitle="Official school updates from administration.">
            {dashboard.announcements.length === 0 ? (
              <p className="nm-muted" style={{ margin: 0 }}>No school announcements yet.</p>
            ) : (
              <div style={{ display: 'grid', gap: '0.75rem' }}>
                {dashboard.announcements.map((ann) => (
                  <div key={ann.announcement_id} style={{ padding: '0.85rem', borderRadius: '12px', border: '1px solid var(--color-border)' }}>
                    <strong>{ann.title}</strong>
                    <div className="nm-muted" style={{ fontSize: '0.78rem', margin: '0.2rem 0' }}>{ann.created_at.slice(0, 10)} &middot; {ann.audience}</div>
                    <p style={{ margin: 0, fontSize: '0.88rem' }}>{ann.body}</p>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card title="Notification History" subtitle="Assignment & deadline reminders.">
            {dashboard.notifications.length === 0 ? (
              <p className="nm-muted" style={{ margin: 0 }}>No notifications logged yet.</p>
            ) : (
              <div style={{ display: 'grid', gap: '0.6rem' }}>
                {dashboard.notifications.map((n) => (
                  <div key={n.notification_id} style={{ padding: '0.75rem', borderRadius: '10px', border: '1px solid var(--color-border)', fontSize: '0.86rem' }}>
                    <strong>{n.notification_type}</strong> &middot; <Badge variant="neutral" size="sm">{n.channel}</Badge>{' '}
                    <Badge variant="default" size="sm">{n.status}</Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}

      {/* Secure Student Linking Request Tab */}
      {tab === 'linking' && (
        <div className="ud-grid-2" style={{ alignItems: 'start' }}>
          <Card
            title={t('guardian.requestLink', 'Request Student Link')}
            subtitle="Requests are verified by the school administrator before student records become accessible."
          >
            <form onSubmit={(e) => void handleLinkSubmit(e)} style={{ display: 'grid', gap: '0.85rem' }}>
              <div>
                <label htmlFor="g-stu-id" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.25rem' }}>
                  Student ID / Profile ID *
                </label>
                <input
                  id="g-stu-id"
                  className="nm-input__field"
                  placeholder="e.g. CLS-2026-0001"
                  value={studentIdentifier}
                  onChange={(e) => setStudentIdentifier(e.target.value)}
                  required
                />
              </div>
              <div>
                <label htmlFor="g-stu-name" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.25rem' }}>
                  Student Full Name *
                </label>
                <input
                  id="g-stu-name"
                  className="nm-input__field"
                  placeholder="e.g. Aarav Thapa"
                  value={studentName}
                  onChange={(e) => setStudentName(e.target.value)}
                  required
                />
              </div>
              <div>
                <label htmlFor="g-rel" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.25rem' }}>
                  Relationship *
                </label>
                <input
                  id="g-rel"
                  className="nm-input__field"
                  placeholder="Father / Mother / Guardian"
                  value={relationship}
                  onChange={(e) => setRelationship(e.target.value)}
                  required
                />
              </div>
              <div>
                <label htmlFor="g-note" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.25rem' }}>
                  Verification Note (Optional)
                </label>
                <textarea
                  id="g-note"
                  rows={2}
                  className="nm-textarea"
                  placeholder="Class, section, or admission details for admin verification"
                  value={verificationNote}
                  onChange={(e) => setVerificationNote(e.target.value)}
                />
              </div>
              <Button type="submit" variant="primary" disabled={submitting}>
                {submitting ? 'Submitting...' : 'Submit Linking Request'}
              </Button>
            </form>
          </Card>

          <Card title="My Linking Requests" subtitle="Track school administrator verification status.">
            {requests.length === 0 ? (
              <p className="nm-muted" style={{ margin: 0 }}>No linking requests submitted yet.</p>
            ) : (
              <div style={{ display: 'grid', gap: '0.7rem' }}>
                {requests.map((r) => (
                  <div key={r.request_id} style={{ padding: '0.85rem', borderRadius: '12px', border: '1px solid var(--color-border)' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.4rem' }}>
                      <strong>{r.student_name_input} ({r.student_identifier_input})</strong>
                      <Badge variant={statusVariant(r.status)} size="sm">{r.status}</Badge>
                    </div>
                    <div className="nm-muted" style={{ fontSize: '0.8rem', marginTop: '0.25rem' }}>
                      {r.relationship_label} &middot; Requested {r.created_at.slice(0, 10)}
                    </div>
                    {r.admin_decision_note && (
                      <div style={{ fontSize: '0.82rem', marginTop: '0.35rem' }}>
                        <strong>Admin Note:</strong> {r.admin_decision_note}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
