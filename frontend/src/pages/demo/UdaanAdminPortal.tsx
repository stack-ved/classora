import React, { useState } from 'react';
import { useUdaanDemo } from '../../demo/UdaanDemoContext';
import { Badge, Button, Card } from '../../components/ui';
import UdaanDemoShell from './UdaanDemoShell';

type AdminTab = 'overview' | 'guardians' | 'classes' | 'teachers' | 'announcements' | 'activity';

export default function UdaanAdminPortal(): React.ReactElement {
  const { state, postDemoAnnouncement, decideDemoGuardianRequest } = useUdaanDemo();
  const [tab, setTab] = useState<AdminTab>('overview');
  const [annTitle, setAnnTitle] = useState('');
  const [annAudience, setAnnAudience] = useState('All Grade 10 Students & Guardians');
  const [annBody, setAnnBody] = useState('');

  const totalSubmissions = state.assignments.reduce((sum, a) => sum + a.submittedCount, 0);
  const totalReviewed = state.assignments.reduce((sum, a) => sum + a.reviewedCount, 0);
  const pendingEvaluations = state.submissions.filter(
    (s) => s.status === 'pending_teacher_review'
  ).length;
  const publishedCount = state.submissions.filter((s) => s.status === 'published').length;

  const handlePostAnnouncement = (e: React.FormEvent) => {
    e.preventDefault();
    if (!annTitle.trim() || !annBody.trim()) return;
    postDemoAnnouncement(annTitle, annAudience, annBody);
    setAnnTitle('');
    setAnnBody('');
  };

  return (
    <UdaanDemoShell activePortal="admin">
      {/* Role Header Banner */}
      <div className="ud-role-banner">
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.4rem' }}>
            <Badge variant="default" size="sm">What the administrator manages</Badge>
            <span className="ud-demo-pill">DEMO · {state.institution.name}</span>
          </div>
          <h1 style={{ fontSize: '1.5rem', margin: '0 0 0.25rem' }}>
            {state.profiles.admin.name} &mdash; Admin Portal
          </h1>
          <p style={{ margin: 0, fontSize: '0.88rem', color: 'var(--color-text-muted)' }}>
            {state.profiles.admin.office} &middot; {state.institution.name},{' '}
            {state.institution.location} &middot; Academic Year {state.institution.academicYear}
          </p>
        </div>
        <Button variant="primary" size="sm" onClick={() => setTab('announcements')}>
          + Post School Announcement
        </Button>
      </div>

      {/* Institution KPI Cards */}
      <div className="ud-grid-4" style={{ marginBottom: '1.25rem' }}>
        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('teachers')}
        >
          <div className="ud-kpi-label">Teacher Accounts</div>
          <div className="ud-kpi-value">{state.institution.totalTeachers}</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            Across {state.institution.totalClasses} classes
          </div>
        </button>

        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('classes')}
        >
          <div className="ud-kpi-label">Student Accounts</div>
          <div className="ud-kpi-value">{state.institution.totalStudents}</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            Avg Attendance: {state.institution.averageAttendance}%
          </div>
        </button>

        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('overview')}
        >
          <div className="ud-kpi-label">Verified Guardians</div>
          <div className="ud-kpi-value">{state.institution.totalGuardians}</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            96.9% family coverage
          </div>
        </button>

        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('activity')}
        >
          <div className="ud-kpi-label">Avg Academic Score</div>
          <div className="ud-kpi-value">{state.institution.averageScore}%</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            {state.activityLog.length} live demo events
          </div>
        </button>
      </div>

      {/* Section Tabs */}
      <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '1.15rem' }}>
        <Button
          size="sm"
          variant={tab === 'overview' ? 'primary' : 'secondary'}
          onClick={() => setTab('overview')}
        >
          Statistics &amp; Health
        </Button>
        <Button
          size="sm"
          variant={tab === 'guardians' ? 'primary' : 'secondary'}
          onClick={() => setTab('guardians')}
        >
          Guardian Verification ({state.guardianLinkRequests.filter((r) => r.status === 'pending').length})
        </Button>
        <Button
          size="sm"
          variant={tab === 'classes' ? 'primary' : 'secondary'}
          onClick={() => setTab('classes')}
        >
          Classes &amp; Subjects
        </Button>
        <Button
          size="sm"
          variant={tab === 'teachers' ? 'primary' : 'secondary'}
          onClick={() => setTab('teachers')}
        >
          Teachers &amp; Accounts
        </Button>
        <Button
          size="sm"
          variant={tab === 'announcements' ? 'primary' : 'secondary'}
          onClick={() => setTab('announcements')}
        >
          Announcements ({state.announcements.length})
        </Button>
        <Button
          size="sm"
          variant={tab === 'activity' ? 'primary' : 'secondary'}
          onClick={() => setTab('activity')}
        >
          System Activity ({state.activityLog.length})
        </Button>
      </div>

      {/* TAB 1: Statistics Overview */}
      {tab === 'overview' && (
        <div className="ud-grid-3">
          <Card title="Assignment Statistics" subtitle="Grade 10-A live demo metrics">
            <div style={{ display: 'grid', gap: '0.5rem', fontSize: '0.9rem' }}>
              <div><strong>Total Assignments:</strong> {state.assignments.length}</div>
              <div><strong>Active Now:</strong> {state.assignments.filter((a) => a.status === 'active').length}</div>
              <div><strong>Completed:</strong> {state.assignments.filter((a) => a.status === 'completed').length}</div>
            </div>
          </Card>

          <Card title="Submission Statistics" subtitle="Synchronized across portals">
            <div style={{ display: 'grid', gap: '0.5rem', fontSize: '0.9rem' }}>
              <div><strong>Total Submitted:</strong> {totalSubmissions}</div>
              <div><strong>Teacher Reviewed:</strong> {totalReviewed}</div>
              <div><strong>Pending Review Queue:</strong> {pendingEvaluations}</div>
            </div>
          </Card>

          <Card title="AI Evaluation Safeguards" subtitle="Human-in-the-loop governance">
            <div style={{ display: 'grid', gap: '0.5rem', fontSize: '0.9rem' }}>
              <div><strong>Published Results:</strong> {publishedCount}</div>
              <div><strong>Auto-Release Without Teacher:</strong> <Badge variant="success" size="sm">Blocked</Badge></div>
              <div><strong>Simulated Notifications Logged:</strong> {state.notifications.length}</div>
            </div>
          </Card>
        </div>
      )}

      {/* TAB 1B: Guardian Verification Demo */}
      {tab === 'guardians' && (
        <Card
          title="Guardian Verification & Student Linking Requests (DEMO)"
          subtitle="Approve or reject guardian linking requests — guardians never auto-verify."
        >
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Guardian</th>
                  <th>Student</th>
                  <th>Relationship</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {state.guardianLinkRequests.map((req) => (
                  <tr key={req.id}>
                    <td><strong>{req.guardianName}</strong></td>
                    <td>{req.studentName} ({req.studentId})</td>
                    <td>{req.relationship}</td>
                    <td>
                      <Badge
                        variant={req.status === 'verified' ? 'success' : req.status === 'pending' ? 'warning' : 'error'}
                        size="sm"
                      >
                        {req.status}
                      </Badge>
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: '0.4rem' }}>
                        <Button size="sm" variant="primary" onClick={() => decideDemoGuardianRequest(req.id, 'verified')}>
                          Approve
                        </Button>
                        <Button size="sm" variant="secondary" onClick={() => decideDemoGuardianRequest(req.id, 'rejected')}>
                          Reject
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* TAB 2: Classes & Subjects */}
      {tab === 'classes' && (
        <Card
          title="Everest Secondary School — Classes & Performance (DEMO)"
          subtitle="Institution-wide classroom completion and average performance."
        >
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Class</th>
                  <th>Lead Teacher</th>
                  <th>Subjects</th>
                  <th>Students</th>
                  <th>Completion</th>
                  <th>Avg Score</th>
                </tr>
              </thead>
              <tbody>
                {state.schoolClasses.map((c) => (
                  <tr key={c.id}>
                    <td><strong>{c.name}</strong></td>
                    <td>{c.teacher}</td>
                    <td>{c.subjects}</td>
                    <td>{c.students}</td>
                    <td>{c.completionRate}%</td>
                    <td><Badge variant="success" size="sm">{c.avgScore}%</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* TAB 3: Teachers & Accounts */}
      {tab === 'teachers' && (
        <Card
          title="Faculty & Account Directory (DEMO)"
          subtitle="Role-separated teacher, student, and guardian accounts."
        >
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Teacher</th>
                  <th>Subjects</th>
                  <th>Assigned Classes</th>
                  <th>Pending Reviews</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {state.schoolTeachers.map((t) => (
                  <tr key={t.id}>
                    <td><strong>{t.name}</strong></td>
                    <td>{t.subjects}</td>
                    <td>{t.classes}</td>
                    <td>{t.name === 'Sita Sharma' ? pendingEvaluations : t.pendingReviews}</td>
                    <td><Badge variant="success" size="sm">{t.status}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* TAB 4: Announcements */}
      {tab === 'announcements' && (
        <div className="ud-grid-2" style={{ alignItems: 'start' }}>
          <Card
            title="Post School Announcement (DEMO)"
            subtitle="Immediately appears in the Guardian Portal under School Updates."
          >
            <form onSubmit={handlePostAnnouncement} style={{ display: 'grid', gap: '0.8rem' }}>
              <div>
                <label htmlFor="ud-ann-title" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.3rem' }}>
                  Announcement Title *
                </label>
                <input
                  id="ud-ann-title"
                  className="nm-input__field"
                  placeholder="e.g. SEE Mathematics Mock Exam Schedule"
                  value={annTitle}
                  onChange={(e) => setAnnTitle(e.target.value)}
                  required
                />
              </div>
              <div>
                <label htmlFor="ud-ann-aud" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.3rem' }}>
                  Audience
                </label>
                <input
                  id="ud-ann-aud"
                  className="nm-input__field"
                  value={annAudience}
                  onChange={(e) => setAnnAudience(e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="ud-ann-body" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.3rem' }}>
                  Message *
                </label>
                <textarea
                  id="ud-ann-body"
                  rows={3}
                  className="nm-textarea"
                  placeholder="Write an update for parents and students..."
                  value={annBody}
                  onChange={(e) => setAnnBody(e.target.value)}
                  required
                />
              </div>
              <Button type="submit" variant="primary" size="sm">
                Publish Demo Announcement
              </Button>
            </form>
          </Card>

          <Card title="Recent Announcements" subtitle="Shared with Everest Secondary School families.">
            <div style={{ display: 'grid', gap: '0.75rem' }}>
              {state.announcements.map((a) => (
                <div
                  key={a.id}
                  style={{
                    padding: '0.85rem',
                    borderRadius: '12px',
                    border: '1px solid var(--color-border)',
                    background: 'var(--color-surface-hover)',
                  }}
                >
                  <strong>{a.title}</strong>
                  <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)', margin: '0.2rem 0 0.35rem' }}>
                    {a.date} &middot; {a.audience}
                  </div>
                  <p style={{ margin: 0, fontSize: '0.86rem' }}>{a.body}</p>
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}

      {/* TAB 5: System Activity */}
      {tab === 'activity' && (
        <Card
          title="Live Demo System Activity Log"
          subtitle="Tracks every action performed across Teacher, Student, Guardian, and Admin portals."
        >
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Actor</th>
                  <th>Role</th>
                  <th>Action</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {state.activityLog.map((item) => (
                  <tr key={item.id}>
                    <td>{item.timestamp}</td>
                    <td><strong>{item.actor}</strong></td>
                    <td><Badge variant="default" size="sm">{item.role}</Badge></td>
                    <td>{item.action}</td>
                    <td>{item.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </UdaanDemoShell>
  );
}
