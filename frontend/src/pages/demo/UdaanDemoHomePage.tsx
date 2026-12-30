import React from 'react';
import { useNavigate } from 'react-router-dom';
import { useUdaanDemo } from '../../demo/UdaanDemoContext';
import { Badge, Button, Card } from '../../components/ui';
import UdaanDemoShell from './UdaanDemoShell';

export default function UdaanDemoHomePage(): React.ReactElement {
  const { state } = useUdaanDemo();
  const navigate = useNavigate();

  const pendingReviews = state.submissions.filter(
    (s) => s.status === 'pending_teacher_review'
  ).length;
  const publishedAarav = state.submissions.filter(
    (s) => s.studentName === state.profiles.student.name && s.status === 'published'
  ).length;
  const aaravSubmittedIds = new Set(
    state.submissions
      .filter((s) => s.studentName === state.profiles.student.name)
      .map((s) => s.assignmentId)
  );
  const aaravPendingWork = state.assignments.filter(
    (a) => a.status === 'active' && !aaravSubmittedIds.has(a.id)
  ).length;

  const portalCards = [
    {
      key: 'teacher',
      path: '/udaan-demo/teacher',
      badge: 'What the teacher sees',
      title: 'Teacher Portal',
      person: `${state.profiles.teacher.name} · ${state.profiles.teacher.role}`,
      summary:
        'Create assignments, inspect AI-assisted step checks & uncertain OCR highlights, adjust marks, and publish approved feedback.',
      stats: `${state.assignments.length} Assignments · ${pendingReviews} Pending Reviews · 32 Students`,
      cta: 'Open Teacher Portal',
    },
    {
      key: 'student',
      path: '/udaan-demo/student',
      badge: 'What the student receives',
      title: 'Student Portal',
      person: `${state.profiles.student.name} · ${state.profiles.student.className}`,
      summary:
        'View active homework & deadlines, submit sample work, track review status, and read teacher-approved corrections.',
      stats: `${aaravPendingWork} To Submit · ${publishedAarav} Published Results · ${state.profiles.student.attendancePercent}% Attendance`,
      cta: 'Open Student Portal',
    },
    {
      key: 'guardian',
      path: '/udaan-demo/guardian',
      badge: 'What the guardian monitors',
      title: 'Guardian Portal',
      person: `${state.profiles.guardian.name} · Father of ${state.profiles.guardian.linkedStudent}`,
      summary:
        'Track attendance, assignment completion, missing work, published teacher comments, and simulated notification logs.',
      stats: `${state.notifications.length} Simulated Alerts · ${publishedAarav} Published Reports`,
      cta: 'Open Guardian Portal',
    },
    {
      key: 'admin',
      path: '/udaan-demo/admin',
      badge: 'What the administrator manages',
      title: 'Admin Portal',
      person: `${state.profiles.admin.name} · ${state.institution.name}`,
      summary:
        'Monitor school-wide teachers, students, guardians, classes, evaluation throughput, announcements, and live activity.',
      stats: `${state.institution.totalStudents} Students · ${state.institution.totalTeachers} Teachers · ${state.institution.totalClasses} Classes`,
      cta: 'Open Admin Portal',
    },
  ];

  return (
    <UdaanDemoShell activePortal="home">
      <section style={{ textAlign: 'center', padding: '1.25rem 0 2rem' }}>
        <div style={{ display: 'flex', justifyContent: 'center', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.9rem' }}>
          <span className="ud-demo-pill">DEMO ENVIRONMENT · NO LOGIN REQUIRED</span>
          <Badge variant="default" size="sm">
            {state.institution.name} · {state.institution.location}
          </Badge>
        </div>

        <h1
          style={{
            fontSize: 'clamp(1.75rem, 3.6vw, 2.7rem)',
            fontWeight: 700,
            letterSpacing: '-0.03em',
            lineHeight: 1.14,
            maxWidth: '820px',
            margin: '0 auto 0.85rem',
          }}
        >
          Welcome to Classora &mdash; UDAAN Hackathon Interactive Demo
        </h1>

        <p
          style={{
            fontSize: 'clamp(0.98rem, 1.5vw, 1.1rem)',
            color: 'var(--color-text-muted)',
            maxWidth: '680px',
            margin: '0 auto 1.5rem',
            lineHeight: 1.6,
          }}
        >
          Explore how teachers, students, guardians and administrators work together in one
          education platform.
        </p>

        {/* End-to-End Interactive Workflow Strip */}
        <div
          className="ud-workflow-strip"
          style={{ justifyContent: 'center', maxWidth: '980px', margin: '0 auto' }}
          aria-label="Interactive demo workflow"
        >
          <span className="ud-workflow-step">1. Create Assignment (Teacher)</span>
          <span aria-hidden="true">&rarr;</span>
          <span className="ud-workflow-step">2. Submit Sample Work (Student)</span>
          <span aria-hidden="true">&rarr;</span>
          <span className="ud-workflow-step">3. AI-Assisted Evaluation</span>
          <span aria-hidden="true">&rarr;</span>
          <span className="ud-workflow-step">4. Teacher Review &amp; Approval</span>
          <span aria-hidden="true">&rarr;</span>
          <span className="ud-workflow-step ud-workflow-step--done">
            5. Published to Student &amp; Guardian
          </span>
        </div>
      </section>

      {/* Four Interactive Portal Cards */}
      <section className="ud-grid-2" aria-label="Interactive Demo Portals">
        {portalCards.map((card) => (
          <div
            key={card.key}
            className="ud-glass-card ud-glass-card--interactive"
            style={{
              padding: '1.5rem',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
              gap: '1rem',
              cursor: 'pointer',
            }}
            onClick={() => navigate(card.path)}
          >
            <div>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: '0.5rem',
                  flexWrap: 'wrap',
                  marginBottom: '0.75rem',
                }}
              >
                <Badge variant="default" size="sm">
                  {card.badge}
                </Badge>
                <span className="ud-demo-pill">DEMO</span>
              </div>

              <h2 style={{ fontSize: '1.35rem', margin: '0 0 0.25rem' }}>{card.title}</h2>
              <p
                style={{
                  fontSize: '0.86rem',
                  fontWeight: 600,
                  color: 'var(--color-primary-navy)',
                  margin: '0 0 0.65rem',
                }}
              >
                {card.person}
              </p>
              <p style={{ fontSize: '0.92rem', color: 'var(--color-text-muted)', margin: 0 }}>
                {card.summary}
              </p>
            </div>

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: '0.75rem',
                flexWrap: 'wrap',
                paddingTop: '0.85rem',
                borderTop: '1px solid var(--color-border-subtle)',
              }}
            >
              <span style={{ fontSize: '0.8rem', color: 'var(--color-text-muted)', fontWeight: 500 }}>
                {card.stats}
              </span>
              <Button
                variant="primary"
                size="sm"
                onClick={(e) => {
                  e.stopPropagation();
                  navigate(card.path);
                }}
              >
                {card.cta} &rarr;
              </Button>
            </div>
          </div>
        ))}
      </section>

      {/* Judge Guide & Isolation Notice */}
      <section style={{ marginTop: '1.5rem' }}>
        <Card
          title="Demo Sandbox Isolation & Judge Walkthrough"
          subtitle="All records below belong to fictional Everest Secondary School and live strictly in browser memory."
        >
          <div className="ud-grid-3" style={{ fontSize: '0.88rem' }}>
            <div>
              <strong>Connected Across Portals</strong>
              <p style={{ margin: '0.3rem 0 0', color: 'var(--color-text-muted)' }}>
                Actions you take in one portal (creating an assignment, submitting work, approving
                AI marks, or posting announcements) immediately reflect in the other three portals.
              </p>
            </div>
            <div>
              <strong>Zero Production Side Effects</strong>
              <p style={{ margin: '0.3rem 0 0', color: 'var(--color-text-muted)' }}>
                No real database records are touched. WhatsApp and email guardian notifications are
                simulated in-memory only — no external messages are ever sent.
              </p>
            </div>
            <div>
              <strong>Suggested 60-Second Flow</strong>
              <p style={{ margin: '0.3rem 0 0', color: 'var(--color-text-muted)' }}>
                Open <strong>Teacher Portal</strong> &rarr; Review Aarav Thapa&apos;s flagged OCR
                step &rarr; Click <strong>Approve &amp; Publish</strong> &rarr; Switch to{' '}
                <strong>Student</strong> and <strong>Guardian</strong> portals to see it live.
              </p>
            </div>
          </div>
        </Card>
      </section>
    </UdaanDemoShell>
  );
}
