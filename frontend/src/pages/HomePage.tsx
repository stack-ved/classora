import React from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useTheme } from '../hooks/useTheme';
import { useAuth } from '../context/AuthContext';
import { LanguageToggle } from '../context/LanguageContext';
import ClassoraLogo from '../components/brand/ClassoraLogo';
import Footer from '../components/layout/Footer';
import { Badge, Button } from '../components/ui';

export default function HomePage(): React.ReactElement {
  const { theme, toggleTheme } = useTheme();
  const { isAuthenticated, fullName, user, accountType } = useAuth();
  const navigate = useNavigate();

  const workspacePath = !accountType
    ? '/onboarding'
    : accountType === 'teacher'
      ? '/teacher'
      : accountType === 'guardian'
        ? '/guardian'
        : accountType === 'administrator'
          ? '/admin'
          : '/student';

  return (
    <div className="cl-landing">
      {/* 1. Sticky Glass Navigation Bar */}
      <header className="cl-landing-nav">
        <div className="cl-landing-nav__inner">
          <Link to="/" style={{ textDecoration: 'none' }}>
            <ClassoraLogo size="md" />
          </Link>

          <nav className="cl-landing-nav__links" aria-label="Landing Navigation">
            <a href="#overview">Overview</a>
            <a href="#workflow">Workflow</a>
            <a href="#subjects">Subjects</a>
            <a href="#security">Teacher Authority</a>
          </nav>

          <div className="nm-actions">
            <Button
              variant="primary"
              size="sm"
              onClick={() => navigate('/udaan-demo')}
            >
              UDAAN Judges Demo
            </Button>
            <LanguageToggle />
            <Button
              variant="secondary"
              size="sm"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
            >
              {theme === 'light' ? 'Dark' : 'Light'}
            </Button>
            {isAuthenticated ? (
              <Button variant="secondary" size="sm" onClick={() => navigate(workspacePath)}>
                Open Workspace
              </Button>
            ) : (
              <>
                <Button variant="secondary" size="sm" onClick={() => navigate('/login')}>
                  Sign In
                </Button>
                <Button variant="secondary" size="sm" onClick={() => navigate('/register')}>
                  Get Started
                </Button>
              </>
            )}
          </div>
        </div>
      </header>

      <main style={{ flex: 1 }}>
        {/* 2. Hero Section */}
        <section className="cl-landing-section cl-landing-section--hero">
          <div className="cl-eyebrow">
            <span>Classora Academic Platform</span>
            <span aria-hidden="true">&middot;</span>
            <span>Mathematics Available Now</span>
          </div>

          <h1 className="cl-hero-title">
            A smarter way to teach.
            <br />A better way to learn.
          </h1>

          <p className="cl-hero-subtitle">
            Classora helps teachers inspect student reasoning, verify mathematical steps with
            transparent evidence, and deliver clear personalized feedback &mdash; while keeping
            educators in complete control of every mark.
          </p>

          <div className="cl-hero-actions">
            <Button variant="primary" size="lg" onClick={() => navigate('/udaan-demo')}>
              UDAAN Judges Demo
            </Button>
            {isAuthenticated ? (
              <Button variant="secondary" size="lg" onClick={() => navigate(workspacePath)}>
                Continue to {accountType === 'teacher' ? 'Teacher Workspace' : accountType === 'administrator' ? 'Administrator Console' : 'Student Portal'} (
                {fullName || user?.email})
              </Button>
            ) : (
              <>
                <Button variant="secondary" size="lg" onClick={() => navigate('/register')}>
                  Create Free Account
                </Button>
                <Button variant="secondary" size="lg" onClick={() => navigate('/login')}>
                  Sign In to Classroom
                </Button>
              </>
            )}
          </div>

          <div
            style={{
              marginTop: '2.25rem',
              display: 'flex',
              flexWrap: 'wrap',
              justifyContent: 'center',
              alignItems: 'center',
              gap: '0.55rem',
            }}
            aria-label="Classora Teaching Cycle"
          >
            {['Plan', 'Teach', 'Assess', 'Understand', 'Improve', 'Communicate'].map((stage, i, arr) => (
              <React.Fragment key={stage}>
                <Badge variant="default" size="sm">
                  {stage}
                </Badge>
                {i < arr.length - 1 && (
                  <span style={{ opacity: 0.45, fontSize: '0.85rem' }} aria-hidden="true">
                    &rarr;
                  </span>
                )}
              </React.Fragment>
            ))}
          </div>
        </section>

        {/* 3. Product Overview */}
        <section id="overview" className="cl-landing-section" style={{ paddingTop: '1.5rem' }}>
          <div className="cl-section-header">
            <div className="cl-section-kicker">Platform Overview</div>
            <h2 className="cl-section-title">Designed for real classrooms, not black boxes.</h2>
            <p>
              Every part of Classora is built around classroom clarity: structured assignments,
              preserved original work, and verifiable step-by-step analysis.
            </p>
          </div>

          <div className="cl-bento-3">
            <div className="cl-glass-panel">
              <div className="cl-step-num">01</div>
              <h3 style={{ marginBottom: '0.5rem', fontSize: '1.05rem' }}>
                Structured Classrooms &amp; Rosters
              </h3>
              <p style={{ fontSize: '0.9rem' }}>
                Create classrooms, invite students with secure enrollment links, assign permanent
                student IDs, and track submission deadlines from one unified workspace.
              </p>
            </div>

            <div className="cl-glass-panel">
              <div className="cl-step-num">02</div>
              <h3 style={{ marginBottom: '0.5rem', fontSize: '1.05rem' }}>
                Intelligent Exam Paper Extraction
              </h3>
              <p style={{ fontSize: '0.9rem' }}>
                Upload multi-page PDF question papers. Classora separates genuine questions and
                subparts from instructions, headings, and examples for teacher confirmation.
              </p>
            </div>

            <div className="cl-glass-panel">
              <div className="cl-step-num">03</div>
              <h3 style={{ marginBottom: '0.5rem', fontSize: '1.05rem' }}>
                Evidence-Backed Evaluation
              </h3>
              <p style={{ fontSize: '0.9rem' }}>
                Handwritten or printed work is transcribed alongside deterministic symbolic
                verification so teachers can inspect every transition before approving marks.
              </p>
            </div>
          </div>
        </section>

        {/* 4. Teacher Workflow & Student Experience */}
        <section id="workflow" className="cl-landing-section">
          <div className="cl-section-header">
            <div className="cl-section-kicker">How Classora Works</div>
            <h2 className="cl-section-title">
              Clear assistance for teachers. Meaningful clarity for students.
            </h2>
          </div>

          <div className="cl-bento-2">
            <div className="cl-glass-panel">
              <Badge variant="default" size="sm">
                For Teachers
              </Badge>
              <h3 style={{ marginTop: '0.85rem', marginBottom: '0.65rem' }}>
                The Teacher Evaluation Workbench
              </h3>
              <p style={{ fontSize: '0.92rem', marginBottom: '1rem' }}>
                Review every submission in four clean layers: the unmodified original document,
                extracted transcription, provisional step-by-step mathematical analysis, and your
                final marks and feedback controls.
              </p>
              <ul
                style={{
                  paddingLeft: '1.2rem',
                  fontSize: '0.88rem',
                  color: 'var(--color-text-muted)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '0.45rem',
                }}
              >
                <li>Correct OCR transcription or adjust per-question marks at any time</li>
                <li>Reopen and revise reviews before publishing to students</li>
                <li>No silent zeros &mdash; uncertain work is explicitly flagged for review</li>
              </ul>
            </div>

            <div className="cl-glass-panel">
              <Badge variant="success" size="sm">
                For Students
              </Badge>
              <h3 style={{ marginTop: '0.85rem', marginBottom: '0.65rem' }}>
                Focused Learning &amp; Transparent Feedback
              </h3>
              <p style={{ fontSize: '0.92rem', marginBottom: '1rem' }}>
                Students join classrooms in seconds, receive in-app notifications for published
                assignments, upload PDFs or photos of handwritten solutions, and view only
                teacher-approved marks and guidance.
              </p>
              <ul
                style={{
                  paddingLeft: '1.2rem',
                  fontSize: '0.88rem',
                  color: 'var(--color-text-muted)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '0.45rem',
                }}
              >
                <li>Permanent student identity across every enrolled classroom</li>
                <li>Clear submission deadlines and on-time / late tracking</li>
                <li>Provisional automated analysis is never exposed before teacher release</li>
              </ul>
            </div>
          </div>
        </section>

        {/* 5. Multi-Subject Vision */}
        <section id="subjects" className="cl-landing-section">
          <div className="cl-section-header">
            <div className="cl-section-kicker">Multi-Subject Architecture</div>
            <h2 className="cl-section-title">
              Starting with Mathematics. Architected for the whole curriculum.
            </h2>
            <p>
              Shared classroom management, document storage, tracking, and teacher approval
              workflows are subject-independent, allowing modular evaluation engines to expand
              cleanly.
            </p>
          </div>

          <div className="cl-bento-3">
            <div className="cl-glass-panel">
              <Badge variant="success" size="sm">
                Available Now
              </Badge>
              <h3 style={{ marginTop: '0.75rem', marginBottom: '0.45rem', fontSize: '1.05rem' }}>
                Mathematics
              </h3>
              <p style={{ fontSize: '0.88rem' }}>
                Deterministic algebraic equivalence, step-by-step transition verification,
                rubric-based partial credit, and handwritten equation OCR.
              </p>
            </div>

            <div className="cl-glass-panel" style={{ opacity: 0.82 }}>
              <Badge variant="neutral" size="sm">
                Planned
              </Badge>
              <h3 style={{ marginTop: '0.75rem', marginBottom: '0.45rem', fontSize: '1.05rem' }}>
                Sciences
              </h3>
              <p style={{ fontSize: '0.88rem' }}>
                Planned modular support for physics derivations, numerical problem verification,
                and structured laboratory rubrics.
              </p>
            </div>

            <div className="cl-glass-panel" style={{ opacity: 0.82 }}>
              <Badge variant="neutral" size="sm">
                Planned
              </Badge>
              <h3 style={{ marginTop: '0.75rem', marginBottom: '0.45rem', fontSize: '1.05rem' }}>
                Humanities &amp; Languages
              </h3>
              <p style={{ fontSize: '0.88rem' }}>
                Planned support for rubric-guided written responses with teacher-owned qualitative
                feedback and revision history.
              </p>
            </div>
          </div>
        </section>

        {/* 6. Security & Teacher Authority */}
        <section id="security" className="cl-landing-section">
          <div className="cl-glass-panel" style={{ padding: '2.25rem' }}>
            <div className="cl-bento-2" style={{ alignItems: 'center' }}>
              <div>
                <div className="cl-section-kicker">Security &amp; Teacher Authority</div>
                <h2 className="cl-section-title" style={{ marginBottom: '0.75rem' }}>
                  AI assists. Teachers decide.
                </h2>
                <p style={{ fontSize: '0.94rem' }}>
                  Classora never autonomously finalizes or publishes grades. Original student
                  uploads are preserved unmodified, every automated check is provisional, and
                  results remain strictly private until explicitly approved and released by the
                  responsible teacher.
                </p>
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                <div
                  style={{
                    padding: '0.9rem 1rem',
                    borderRadius: '12px',
                    border: '1px solid var(--color-border-subtle)',
                    background: 'var(--color-surface-hover)',
                    fontSize: '0.86rem',
                  }}
                >
                  <strong>Verified Authentication &amp; Role Boundaries</strong>
                  <p style={{ fontSize: '0.82rem', marginTop: '0.2rem' }}>
                    Supabase Auth with asymmetric ES256 JWT verification and server-controlled
                    student, teacher, and administrator roles.
                  </p>
                </div>
                <div
                  style={{
                    padding: '0.9rem 1rem',
                    borderRadius: '12px',
                    border: '1px solid var(--color-border-subtle)',
                    background: 'var(--color-surface-hover)',
                    fontSize: '0.86rem',
                  }}
                >
                  <strong>Explicit Approval Gate</strong>
                  <p style={{ fontSize: '0.82rem', marginTop: '0.2rem' }}>
                    Database-level constraints ensure no result can be released to a student
                    without prior teacher approval.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* 7. Final Call to Action */}
        <section
          className="cl-landing-section"
          style={{ textAlign: 'center', paddingTop: '2rem', paddingBottom: '4.5rem' }}
        >
          <h2 className="cl-section-title">Ready to bring clarity to your classroom?</h2>
          <p style={{ maxWidth: '520px', margin: '0 auto 1.75rem', fontSize: '0.95rem' }}>
            Sign in with Google or email to create your first classroom or join your teacher&apos;s
            course.
          </p>
          <div className="cl-hero-actions">
            <Button
              variant="primary"
              size="lg"
              onClick={() => navigate(isAuthenticated ? workspacePath : '/register')}
            >
              {isAuthenticated ? 'Open Your Workspace' : 'Create Your Classora Account'}
            </Button>
            {!isAuthenticated && (
              <Button variant="secondary" size="lg" onClick={() => navigate('/login')}>
                Sign In
              </Button>
            )}
          </div>
        </section>
      </main>

      <Footer variant="full" />
    </div>
  );
}
