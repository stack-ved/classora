import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useUdaanDemo } from '../../demo/UdaanDemoContext';
import { Badge, Button, Card } from '../../components/ui';
import UdaanDemoShell from './UdaanDemoShell';

type GuardianTab = 'overview' | 'reports' | 'notifications' | 'announcements';

export default function UdaanGuardianPortal(): React.ReactElement {
  const { state } = useUdaanDemo();
  const navigate = useNavigate();
  const [tab, setTab] = useState<GuardianTab>('overview');

  const studentName = state.profiles.student.name;
  const studentSubs = state.submissions.filter((s) => s.studentName === studentName);
  const submittedIds = new Set(studentSubs.map((s) => s.assignmentId));
  const missingAssignments = state.assignments.filter(
    (a) => a.status === 'active' && !submittedIds.has(a.id)
  );
  const publishedReports = studentSubs.filter((s) => s.status === 'published');

  const completionPct = Math.round(
    (studentSubs.length / Math.max(1, state.assignments.length)) * 100
  );
  const avgScore =
    publishedReports.length > 0
      ? Math.round(
          publishedReports.reduce(
            (sum, r) => sum + ((r.teacherFinalTotal ?? 0) / r.totalMaxMarks) * 100,
            0
          ) / publishedReports.length
        )
      : 90;

  return (
    <UdaanDemoShell activePortal="guardian">
      {/* Role Header Banner */}
      <div className="ud-role-banner">
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.4rem' }}>
            <Badge variant="default" size="sm">What the guardian monitors</Badge>
            <span className="ud-demo-pill">DEMO · {state.institution.name}</span>
          </div>
          <h1 style={{ fontSize: '1.5rem', margin: '0 0 0.25rem' }}>
            {state.profiles.guardian.name} &mdash; Guardian Portal
          </h1>
          <p style={{ margin: 0, fontSize: '0.88rem', color: 'var(--color-text-muted)' }}>
            {state.profiles.guardian.relation} &middot; Linked Student:{' '}
            <strong>{state.profiles.guardian.linkedStudent}</strong> (
            {state.profiles.guardian.linkedStudentClass}) &middot;{' '}
            <code>{state.profiles.guardian.maskedPhone}</code>
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          <Button variant="secondary" size="sm" onClick={() => navigate('/udaan-demo/teacher')}>
            Teacher Portal &rarr;
          </Button>
          <Button variant="secondary" size="sm" onClick={() => navigate('/udaan-demo/student')}>
            Student Portal &rarr;
          </Button>
        </div>
      </div>

      {/* Clickable KPI Cards */}
      <div className="ud-grid-4" style={{ marginBottom: '1.25rem' }}>
        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('overview')}
        >
          <div className="ud-kpi-label">Attendance Overview</div>
          <div className="ud-kpi-value">{state.profiles.student.attendancePercent}%</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            {state.profiles.student.daysPresent} / {state.profiles.student.totalSchoolDays} school days
          </div>
        </button>

        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('overview')}
        >
          <div className="ud-kpi-label">Assignment Completion</div>
          <div className="ud-kpi-value">{completionPct}%</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            {studentSubs.length} of {state.assignments.length} submitted
          </div>
        </button>

        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('overview')}
        >
          <div className="ud-kpi-label">Pending / Missing Work</div>
          <div className="ud-kpi-value">{missingAssignments.length}</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            Upcoming homework due
          </div>
        </button>

        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('reports')}
        >
          <div className="ud-kpi-label">Academic Performance</div>
          <div className="ud-kpi-value">{avgScore}%</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            {publishedReports.length} published teacher report(s)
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
          Child Progress Overview
        </Button>
        <Button
          size="sm"
          variant={tab === 'reports' ? 'primary' : 'secondary'}
          onClick={() => setTab('reports')}
        >
          Published Reports &amp; Teacher Comments ({publishedReports.length})
        </Button>
        <Button
          size="sm"
          variant={tab === 'notifications' ? 'primary' : 'secondary'}
          onClick={() => setTab('notifications')}
        >
          Notification History ({state.notifications.length})
        </Button>
        <Button
          size="sm"
          variant={tab === 'announcements' ? 'primary' : 'secondary'}
          onClick={() => setTab('announcements')}
        >
          School Updates ({state.announcements.length})
        </Button>
      </div>

      {/* TAB 1: Overview */}
      {tab === 'overview' && (
        <div className="ud-grid-2">
          <Card
            title="Upcoming & Missing Assignments (DEMO)"
            subtitle={`Assignments ${studentName} has not submitted yet.`}
          >
            {missingAssignments.length === 0 ? (
              <p style={{ margin: 0, color: 'var(--color-success-text)', fontSize: '0.9rem' }}>
                All active assignments have been submitted on time!
              </p>
            ) : (
              <div style={{ display: 'grid', gap: '0.75rem' }}>
                {missingAssignments.map((a) => (
                  <div
                    key={a.id}
                    style={{
                      padding: '0.85rem 1rem',
                      borderRadius: '12px',
                      border: '1px solid var(--color-warning-border)',
                      background: 'var(--color-warning-bg)',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.4rem' }}>
                      <strong>{a.title}</strong>
                      <Badge variant="warning" size="sm">{a.dueLabel}</Badge>
                    </div>
                    <div style={{ fontSize: '0.82rem', marginTop: '0.25rem', color: 'var(--color-warning-text)' }}>
                      {a.subject} &middot; Teacher: {a.teacherName} &middot; {a.maxMarks} marks
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card
            title="Areas Where Aarav Excels & Needs Support"
            subtitle="Compiled strictly from Sita Sharma's approved reviews."
          >
            <div style={{ display: 'grid', gap: '0.8rem', fontSize: '0.9rem' }}>
              <div>
                <strong>Attendance:</strong> {state.profiles.student.attendancePercent}% (
                {state.profiles.student.daysPresent}/{state.profiles.student.totalSchoolDays} days)
                <div className="ud-progress-bar" style={{ marginTop: '0.35rem' }}>
                  <div
                    className="ud-progress-bar__fill"
                    style={{ width: `${state.profiles.student.attendancePercent}%` }}
                  />
                </div>
              </div>
              <div>
                <strong>Strengths:</strong> Strong factorization, neat graphical work, and punctual
                submissions.
              </div>
              <div>
                <strong>Needs Practice:</strong> Checking negative signs in multi-step algebra and
                labeling graph axes.
              </div>
            </div>
          </Card>
        </div>
      )}

      {/* TAB 2: Published Reports & Teacher Comments */}
      {tab === 'reports' && (
        <div style={{ display: 'grid', gap: '1rem' }}>
          {publishedReports.map((rep) => {
            const pct = Math.round(((rep.teacherFinalTotal ?? 0) / rep.totalMaxMarks) * 100);
            return (
              <Card
                key={rep.id}
                title={`${rep.assignmentTitle} — ${rep.teacherFinalTotal}/${rep.totalMaxMarks} (${pct}%)`}
                subtitle={`${rep.subject} · Verified & published by ${state.profiles.teacher.name} (${rep.publishedAt ?? 'Recently'})`}
              >
                <p style={{ margin: '0 0 0.75rem', fontSize: '0.92rem' }}>
                  <strong>Teacher Comment:</strong> &ldquo;{rep.teacherFeedback}&rdquo;
                </p>
                <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                  {rep.questions.map((q) => (
                    <Badge key={q.id} variant="neutral" size="sm">
                      {q.questionNumber}: {q.teacherMarks}/{q.maxMarks}
                    </Badge>
                  ))}
                </div>
              </Card>
            );
          })}
        </div>
      )}

      {/* TAB 3: Simulated Notification History */}
      {tab === 'notifications' && (
        <Card
          title="Guardian Notification History (SIMULATED)"
          subtitle="All notifications below are simulated in-memory for the UDAAN Demo — zero real WhatsApp messages or emails are sent."
        >
          <div style={{ display: 'grid', gap: '0.75rem' }}>
            {state.notifications.map((n) => (
              <div
                key={n.id}
                style={{
                  padding: '0.9rem 1rem',
                  borderRadius: '14px',
                  border: '1px solid var(--color-border)',
                  background: 'var(--color-surface-hover)',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
                  <strong>{n.title}</strong>
                  <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                    <Badge variant="default" size="sm">{n.channel}</Badge>
                    <Badge variant="neutral" size="sm">{n.status}</Badge>
                  </div>
                </div>
                <p style={{ margin: '0.4rem 0 0.25rem', fontSize: '0.88rem' }}>{n.message}</p>
                <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
                  To: {n.recipient} &middot; {n.timestamp}
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* TAB 4: School Announcements */}
      {tab === 'announcements' && (
        <div style={{ display: 'grid', gap: '0.9rem' }}>
          {state.announcements.map((ann) => (
            <Card key={ann.id} title={ann.title} subtitle={`${ann.date} · ${ann.audience} · By ${ann.author}`}>
              <p style={{ margin: 0, fontSize: '0.9rem', color: 'var(--color-text-muted)' }}>
                {ann.body}
              </p>
            </Card>
          ))}
        </div>
      )}
    </UdaanDemoShell>
  );
}
