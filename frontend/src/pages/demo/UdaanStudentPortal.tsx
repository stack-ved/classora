import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useUdaanDemo } from '../../demo/UdaanDemoContext';
import { Badge, Button, Card } from '../../components/ui';
import UdaanDemoShell from './UdaanDemoShell';

type StudentTab = 'assignments' | 'submissions' | 'results' | 'progress' | 'discussions';

export default function UdaanStudentPortal(): React.ReactElement {
  const {
    state,
    submitDemoWork,
    createDemoDiscussion,
    replyDemoDiscussion,
    toggleDemoDiscussionHelpful,
  } = useUdaanDemo();
  const navigate = useNavigate();

  const [tab, setTab] = useState<StudentTab>('assignments');
  const [discCat, setDiscCat] = useState('Mathematics');
  const [discTitle, setDiscTitle] = useState('');
  const [discBody, setDiscBody] = useState('');
  const [replyDrafts, setReplyDrafts] = useState<Record<string, string>>({});
  const [submittingAsgId, setSubmittingAsgId] = useState<string | null>(null);
  const [sampleNotes, setSampleNotes] = useState(
    'Step 1: Applied tan(30°) = height / 20m -> height = 20 / √3 ≈ 11.55m. Diagram included on page 2.'
  );
  const [expandedResultId, setExpandedResultId] = useState<string | null>(null);

  const studentName = state.profiles.student.name;
  const mySubmissions = state.submissions.filter((s) => s.studentName === studentName);
  const submittedAssignmentIds = new Set(mySubmissions.map((s) => s.assignmentId));

  const pendingAssignments = state.assignments.filter(
    (a) => a.status === 'active' && !submittedAssignmentIds.has(a.id)
  );
  const pendingEvaluations = mySubmissions.filter(
    (s) => s.status === 'pending_teacher_review'
  );
  const publishedResults = mySubmissions.filter((s) => s.status === 'published');

  const avgPublishedPercent =
    publishedResults.length > 0
      ? Math.round(
          publishedResults.reduce(
            (sum, r) => sum + ((r.teacherFinalTotal ?? 0) / r.totalMaxMarks) * 100,
            0
          ) / publishedResults.length
        )
      : 90;

  const handleConfirmSampleSubmit = (assignmentId: string) => {
    submitDemoWork(assignmentId, sampleNotes);
    setSubmittingAsgId(null);
    setTab('submissions');
  };

  return (
    <UdaanDemoShell activePortal="student">
      {/* Role Header Banner */}
      <div className="ud-role-banner">
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.4rem' }}>
            <Badge variant="success" size="sm">What the student receives</Badge>
            <span className="ud-demo-pill">DEMO · {state.institution.name}</span>
          </div>
          <h1 style={{ fontSize: '1.5rem', margin: '0 0 0.25rem' }}>
            {state.profiles.student.name} &mdash; Student Portal
          </h1>
          <p style={{ margin: 0, fontSize: '0.88rem', color: 'var(--color-text-muted)' }}>
            {state.profiles.student.className} &middot; Roll #{state.profiles.student.rollNo}{' '}
            &middot; ID: <code>{state.profiles.student.studentId}</code> &middot; Subjects:{' '}
            <strong>{state.profiles.student.subjects.join(', ')}</strong>
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          <Button variant="secondary" size="sm" onClick={() => navigate('/udaan-demo/teacher')}>
            Switch to Teacher &rarr;
          </Button>
          <Button variant="secondary" size="sm" onClick={() => navigate('/udaan-demo/guardian')}>
            Switch to Guardian &rarr;
          </Button>
        </div>
      </div>

      {/* Student Workflow Strip */}
      <div className="ud-workflow-strip" aria-label="Student assignment workflow">
        <span className="ud-workflow-step ud-workflow-step--done">View Assignment</span>
        <span aria-hidden="true">&rarr;</span>
        <span className="ud-workflow-step">Submit Sample Work</span>
        <span aria-hidden="true">&rarr;</span>
        <span className="ud-workflow-step">Track Status</span>
        <span aria-hidden="true">&rarr;</span>
        <span className="ud-workflow-step ud-workflow-step--done">View Published Feedback</span>
      </div>

      {/* Clickable KPI Cards */}
      <div className="ud-grid-4" style={{ marginBottom: '1.25rem' }}>
        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('assignments')}
        >
          <div className="ud-kpi-label">Active To Submit</div>
          <div className="ud-kpi-value">{pendingAssignments.length}</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            Upcoming deadlines
          </div>
        </button>

        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('submissions')}
        >
          <div className="ud-kpi-label">Pending Evaluations</div>
          <div className="ud-kpi-value">{pendingEvaluations.length}</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            Waiting for Sita Sharma
          </div>
        </button>

        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('results')}
        >
          <div className="ud-kpi-label">Published Results</div>
          <div className="ud-kpi-value">{publishedResults.length}</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            Teacher-approved feedback
          </div>
        </button>

        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('progress')}
        >
          <div className="ud-kpi-label">Learning Progress</div>
          <div className="ud-kpi-value">{avgPublishedPercent}%</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            Attendance: {state.profiles.student.attendancePercent}%
          </div>
        </button>
      </div>

      {/* Section Tabs */}
      <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '1.15rem' }}>
        <Button
          size="sm"
          variant={tab === 'assignments' ? 'primary' : 'secondary'}
          onClick={() => setTab('assignments')}
        >
          Active Assignments ({pendingAssignments.length})
        </Button>
        <Button
          size="sm"
          variant={tab === 'submissions' ? 'primary' : 'secondary'}
          onClick={() => setTab('submissions')}
        >
          Submission History ({mySubmissions.length})
        </Button>
        <Button
          size="sm"
          variant={tab === 'results' ? 'primary' : 'secondary'}
          onClick={() => setTab('results')}
        >
          Published Feedback ({publishedResults.length})
        </Button>
        <Button
          size="sm"
          variant={tab === 'progress' ? 'primary' : 'secondary'}
          onClick={() => setTab('progress')}
        >
          Learning Progress
        </Button>
        <Button
          size="sm"
          variant={tab === 'discussions' ? 'primary' : 'secondary'}
          onClick={() => setTab('discussions')}
        >
          Student Discussions ({state.discussions.length})
        </Button>
      </div>

      {/* TAB 1: Active Assignments & Submit Sample Work */}
      {tab === 'assignments' && (
        <div style={{ display: 'grid', gap: '1rem' }}>
          {pendingAssignments.length === 0 ? (
            <Card title="All Active Assignments Submitted!" subtitle="Great job — Aarav Thapa has no pending uploads.">
              <p style={{ margin: 0, fontSize: '0.9rem', color: 'var(--color-text-muted)' }}>
                Switch to the <strong>Teacher Portal</strong> to review Aarav&apos;s submitted work
                and publish feedback, or create a new assignment.
              </p>
            </Card>
          ) : (
            pendingAssignments.map((asg) => (
              <Card
                key={asg.id}
                title={asg.title}
                subtitle={`${asg.subject} · Teacher: ${asg.teacherName} · ${asg.dueLabel} · ${asg.maxMarks} marks`}
              >
                <p style={{ margin: '0 0 0.85rem', fontSize: '0.9rem', color: 'var(--color-text-muted)' }}>
                  {asg.description}
                </p>

                {submittingAsgId === asg.id ? (
                  <div
                    style={{
                      padding: '1rem',
                      borderRadius: '14px',
                      background: 'var(--color-surface-hover)',
                      border: '1px solid var(--color-border)',
                      display: 'grid',
                      gap: '0.75rem',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
                      <strong>Simulated Handwritten Upload (DEMO)</strong>
                      <Badge variant="default" size="sm">sample-solution-page1.pdf</Badge>
                    </div>
                    <label style={{ fontSize: '0.84rem', fontWeight: 600 }}>
                      Sample Working Summary
                      <textarea
                        rows={3}
                        className="nm-textarea"
                        style={{ marginTop: '0.35rem' }}
                        value={sampleNotes}
                        onChange={(e) => setSampleNotes(e.target.value)}
                      />
                    </label>
                    <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
                      <Button variant="primary" size="sm" onClick={() => handleConfirmSampleSubmit(asg.id)}>
                        Confirm &amp; Submit Sample Work (DEMO)
                      </Button>
                      <Button variant="secondary" size="sm" onClick={() => setSubmittingAsgId(null)}>
                        Cancel
                      </Button>
                    </div>
                  </div>
                ) : (
                  <Button variant="primary" size="sm" onClick={() => setSubmittingAsgId(asg.id)}>
                    Submit Sample Work (DEMO)
                  </Button>
                )}
              </Card>
            ))
          )}
        </div>
      )}

      {/* TAB 2: Submission History & Pending Evaluations */}
      {tab === 'submissions' && (
        <Card
          title="Submission History & Live Status (DEMO)"
          subtitle="Provisional AI evaluations remain hidden from students until Sita Sharma reviews and publishes."
        >
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Assignment</th>
                  <th>Subject</th>
                  <th>Submitted</th>
                  <th>Status</th>
                  <th>Result</th>
                </tr>
              </thead>
              <tbody>
                {mySubmissions.map((sub) => (
                  <tr key={sub.id}>
                    <td><strong>{sub.assignmentTitle}</strong></td>
                    <td>{sub.subject}</td>
                    <td>{sub.submittedAt}</td>
                    <td>
                      <Badge variant={sub.status === 'published' ? 'success' : 'warning'} size="sm">
                        {sub.status === 'published' ? 'Feedback Published' : 'Waiting for Teacher'}
                      </Badge>
                    </td>
                    <td>
                      {sub.status === 'published' ? (
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => {
                            setExpandedResultId(sub.id);
                            setTab('results');
                          }}
                        >
                          {sub.teacherFinalTotal}/{sub.totalMaxMarks} &mdash; View
                        </Button>
                      ) : (
                        <span style={{ fontSize: '0.82rem', color: 'var(--color-text-muted)' }}>
                          In teacher review
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* TAB 3: Published Results, Marks & Question-Level Corrections */}
      {tab === 'results' && (
        <div style={{ display: 'grid', gap: '1rem' }}>
          {publishedResults.map((res) => {
            const pct = Math.round(((res.teacherFinalTotal ?? 0) / res.totalMaxMarks) * 100);
            const isExpanded = expandedResultId === res.id || publishedResults.length === 1;
            return (
              <Card
                key={res.id}
                title={`${res.assignmentTitle} — ${res.teacherFinalTotal}/${res.totalMaxMarks} (${pct}%)`}
                subtitle={`${res.subject} · Published ${res.publishedAt ?? 'Recently'} by ${state.profiles.teacher.name}`}
              >
                <div
                  style={{
                    padding: '0.9rem 1rem',
                    borderRadius: '12px',
                    background: 'var(--color-success-bg)',
                    border: '1px solid var(--color-success-border)',
                    color: 'var(--color-success-text)',
                    fontSize: '0.9rem',
                    marginBottom: '0.9rem',
                  }}
                >
                  <strong>Teacher Feedback ({state.profiles.teacher.name}):</strong>{' '}
                  {res.teacherFeedback}
                </div>

                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => setExpandedResultId(isExpanded ? null : res.id)}
                  style={{ marginBottom: isExpanded ? '0.85rem' : 0 }}
                >
                  {isExpanded ? 'Hide Question-Level Corrections' : 'View Question-Level Corrections'}
                </Button>

                {isExpanded && (
                  <div style={{ display: 'grid', gap: '0.65rem' }}>
                    {res.questions.map((q) => (
                      <div
                        key={q.id}
                        style={{
                          padding: '0.8rem 0.95rem',
                          borderRadius: '12px',
                          border: '1px solid var(--color-border)',
                          background: 'var(--color-surface-hover)',
                          fontSize: '0.86rem',
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', gap: '0.5rem', flexWrap: 'wrap' }}>
                          <strong>{q.questionNumber}: {q.prompt}</strong>
                          <Badge variant="success" size="sm">
                            {q.teacherMarks} / {q.maxMarks} marks
                          </Badge>
                        </div>
                        <div style={{ marginTop: '0.35rem', color: 'var(--color-text-muted)' }}>
                          <strong>Teacher Note:</strong> {q.teacherCorrection}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            );
          })}
        </div>
      )}

      {/* TAB 4: Learning Progress */}
      {tab === 'progress' && (
        <div className="ud-grid-2">
          <Card title="Subject Mastery (DEMO)" subtitle="Computed from teacher-approved results.">
            <div style={{ display: 'grid', gap: '0.9rem' }}>
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.86rem', marginBottom: '0.3rem' }}>
                  <span>Compulsory Mathematics</span>
                  <strong>{avgPublishedPercent}%</strong>
                </div>
                <div className="ud-progress-bar">
                  <div className="ud-progress-bar__fill" style={{ width: `${avgPublishedPercent}%` }} />
                </div>
              </div>
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.86rem', marginBottom: '0.3rem' }}>
                  <span>Optional Mathematics</span>
                  <strong>86%</strong>
                </div>
                <div className="ud-progress-bar">
                  <div className="ud-progress-bar__fill" style={{ width: '86%' }} />
                </div>
              </div>
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.86rem', marginBottom: '0.3rem' }}>
                  <span>Attendance Consistency</span>
                  <strong>{state.profiles.student.attendancePercent}%</strong>
                </div>
                <div className="ud-progress-bar">
                  <div className="ud-progress-bar__fill" style={{ width: `${state.profiles.student.attendancePercent}%` }} />
                </div>
              </div>
            </div>
          </Card>

          <Card title="Strengths & Next Focus" subtitle="Actionable guidance for Aarav Thapa.">
            <ul style={{ margin: 0, paddingLeft: '1.2rem', display: 'grid', gap: '0.55rem', fontSize: '0.9rem' }}>
              <li><strong>Strength:</strong> Clear algebraic factorization and structured elimination steps.</li>
              <li><strong>Focus Area:</strong> Double-check negative signs and always state final root values.</li>
              <li><strong>Linked Guardian:</strong> {state.profiles.student.guardianName} receives teacher-approved reports automatically.</li>
            </ul>
          </Card>
        </div>
      )}

      {/* TAB 5: Interactive Student Discussions (DEMO) */}
      {tab === 'discussions' && (
        <div style={{ display: 'grid', gap: '1rem' }}>
          <Card title="Ask a Question (DEMO Student Discussion)" subtitle="Simulated discussion board — isolated from real database records.">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (!discTitle.trim() || !discBody.trim()) return;
                createDemoDiscussion(discCat, discTitle, discBody);
                setDiscTitle('');
                setDiscBody('');
              }}
              style={{ display: 'grid', gap: '0.7rem' }}
            >
              <div className="ud-grid-2">
                <select className="nm-select" value={discCat} onChange={(e) => setDiscCat(e.target.value)}>
                  <option value="Mathematics">Mathematics</option>
                  <option value="Science">Science</option>
                  <option value="English">English</option>
                  <option value="Computer Science">Computer Science</option>
                  <option value="General Questions">General Questions</option>
                  <option value="Assignment Discussion">Assignment Discussion</option>
                </select>
                <input
                  className="nm-input__field"
                  placeholder="Question title..."
                  value={discTitle}
                  onChange={(e) => setDiscTitle(e.target.value)}
                  required
                />
              </div>
              <textarea
                rows={2}
                className="nm-textarea"
                placeholder="Write your academic question..."
                value={discBody}
                onChange={(e) => setDiscBody(e.target.value)}
                required
              />
              <div>
                <Button type="submit" variant="primary" size="sm">
                  Post Demo Question
                </Button>
              </div>
            </form>
          </Card>

          {state.discussions.map((post) => (
            <Card
              key={post.id}
              title={post.title}
              subtitle={`${post.category} · By ${post.authorName} (${post.authorRole}) · ${post.createdAt}`}
            >
              <p style={{ margin: '0 0 0.75rem', fontSize: '0.9rem' }}>{post.content}</p>
              <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.85rem' }}>
                <Button
                  size="sm"
                  variant={post.userReacted ? 'primary' : 'secondary'}
                  onClick={() => toggleDemoDiscussionHelpful(post.id)}
                >
                  Helpful ({post.helpfulCount})
                </Button>
                {post.isPinned && <Badge variant="success" size="sm">Pinned by Teacher</Badge>}
              </div>
              <div style={{ display: 'grid', gap: '0.5rem', marginBottom: '0.75rem' }}>
                {post.replies.map((r) => (
                  <div key={r.id} style={{ padding: '0.65rem 0.85rem', borderRadius: '10px', background: 'var(--color-surface-hover)', fontSize: '0.86rem' }}>
                    <strong>{r.authorName}</strong> ({r.authorRole}): {r.content}
                  </div>
                ))}
              </div>
              <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                <input
                  className="nm-input__field"
                  style={{ flex: '1 1 220px' }}
                  placeholder="Write a demo reply..."
                  value={replyDrafts[post.id] ?? ''}
                  onChange={(e) => setReplyDrafts((d) => ({ ...d, [post.id]: e.target.value }))}
                />
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    const txt = replyDrafts[post.id] ?? '';
                    if (!txt.trim()) return;
                    replyDemoDiscussion(post.id, txt, state.profiles.student.name, 'Student');
                    setReplyDrafts((d) => ({ ...d, [post.id]: '' }));
                  }}
                >
                  Reply
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}
    </UdaanDemoShell>
  );
}
