import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useUdaanDemo } from '../../demo/UdaanDemoContext';
import { Badge, Button, Card } from '../../components/ui';
import UdaanDemoShell from './UdaanDemoShell';

type TeacherViewTab = 'review' | 'assignments' | 'create' | 'published' | 'performance';

export default function UdaanTeacherPortal(): React.ReactElement {
  const {
    state,
    createDemoAssignment,
    updateDemoQuestionReview,
    publishDemoFeedback,
  } = useUdaanDemo();
  const navigate = useNavigate();

  const [tab, setTab] = useState<TeacherViewTab>('review');
  const [selectedSubId, setSelectedSubId] = useState<string>(
    state.submissions.find((s) => s.status === 'pending_teacher_review')?.id ??
      state.submissions[0]?.id ??
      ''
  );
  const [feedbackDraft, setFeedbackDraft] = useState<string>('');

  // Create assignment form state
  const [asgTitle, setAsgTitle] = useState('');
  const [asgSubject, setAsgSubject] = useState('Compulsory Mathematics');
  const [asgDueDate, setAsgDueDate] = useState('2027-01-10');
  const [asgMaxMarks, setAsgMaxMarks] = useState('20');
  const [asgDesc, setAsgDesc] = useState('');

  const selectedSub =
    state.submissions.find((s) => s.id === selectedSubId) ?? state.submissions[0] ?? null;

  useEffect(() => {
    if (selectedSub) {
      setFeedbackDraft(selectedSub.teacherFeedback);
    }
  }, [selectedSub?.id]);

  const activeAssignments = state.assignments.filter((a) => a.status === 'active');
  const pendingSubs = state.submissions.filter((s) => s.status === 'pending_teacher_review');
  const publishedSubs = state.submissions.filter((s) => s.status === 'published');
  const totalSubmitted = state.assignments.reduce((sum, a) => sum + a.submittedCount, 0);

  const handleCreateAssignment = (e: React.FormEvent) => {
    e.preventDefault();
    if (!asgTitle.trim()) return;
    createDemoAssignment({
      title: asgTitle,
      subject: asgSubject,
      dueDate: asgDueDate,
      maxMarks: Number(asgMaxMarks) || 20,
      description: asgDesc,
    });
    setAsgTitle('');
    setAsgDesc('');
    setTab('assignments');
  };

  return (
    <UdaanDemoShell activePortal="teacher">
      {/* Role Header Banner */}
      <div className="ud-role-banner">
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.4rem' }}>
            <Badge variant="default" size="sm">What the teacher sees</Badge>
            <span className="ud-demo-pill">DEMO · {state.institution.name}</span>
          </div>
          <h1 style={{ fontSize: '1.5rem', margin: '0 0 0.25rem' }}>
            {state.profiles.teacher.name} &mdash; Teacher Portal
          </h1>
          <p style={{ margin: 0, fontSize: '0.88rem', color: 'var(--color-text-muted)' }}>
            {state.profiles.teacher.role} &middot; Classes:{' '}
            <strong>{state.profiles.teacher.classes.join(', ')}</strong> &middot; Subjects:{' '}
            <strong>{state.profiles.teacher.subjects.join(', ')}</strong>
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          <Button variant="primary" size="sm" onClick={() => setTab('create')}>
            + Create Demo Assignment
          </Button>
          <Button variant="secondary" size="sm" onClick={() => navigate('/udaan-demo/student')}>
            View Student Portal &rarr;
          </Button>
        </div>
      </div>

      {/* End-to-End Teacher Workflow Strip */}
      <div className="ud-workflow-strip" aria-label="Teacher evaluation workflow">
        <span className="ud-workflow-step ud-workflow-step--done">Create Assignment</span>
        <span aria-hidden="true">&rarr;</span>
        <span className="ud-workflow-step ud-workflow-step--done">Student Submission</span>
        <span aria-hidden="true">&rarr;</span>
        <span className="ud-workflow-step ud-workflow-step--done">AI-Assisted Evaluation</span>
        <span aria-hidden="true">&rarr;</span>
        <span className="ud-workflow-step">Teacher Review</span>
        <span aria-hidden="true">&rarr;</span>
        <span className="ud-workflow-step">Publish Feedback</span>
      </div>

      {/* Clickable KPI Cards */}
      <div className="ud-grid-4" style={{ marginBottom: '1.25rem' }}>
        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('performance')}
        >
          <div className="ud-kpi-label">Total Students (10-A)</div>
          <div className="ud-kpi-value">32</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            Click to view class performance
          </div>
        </button>

        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('assignments')}
        >
          <div className="ud-kpi-label">Active Assignments</div>
          <div className="ud-kpi-value">{activeAssignments.length}</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            {state.assignments.length} total created
          </div>
        </button>

        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('review')}
        >
          <div className="ud-kpi-label">Submitted Assignments</div>
          <div className="ud-kpi-value">{totalSubmitted}</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            Across Grade 10-A
          </div>
        </button>

        <button
          type="button"
          className="ud-glass-card ud-glass-card--interactive ud-kpi-card"
          onClick={() => setTab('review')}
        >
          <div className="ud-kpi-label">Pending Reviews</div>
          <div className="ud-kpi-value">{pendingSubs.length}</div>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
            AI suggestions ready to verify
          </div>
        </button>
      </div>

      {/* Section Tabs */}
      <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '1.15rem' }}>
        <Button
          size="sm"
          variant={tab === 'review' ? 'primary' : 'secondary'}
          onClick={() => setTab('review')}
        >
          Pending Reviews &amp; AI Check ({pendingSubs.length})
        </Button>
        <Button
          size="sm"
          variant={tab === 'assignments' ? 'primary' : 'secondary'}
          onClick={() => setTab('assignments')}
        >
          Assignments ({state.assignments.length})
        </Button>
        <Button
          size="sm"
          variant={tab === 'create' ? 'primary' : 'secondary'}
          onClick={() => setTab('create')}
        >
          Create Assignment
        </Button>
        <Button
          size="sm"
          variant={tab === 'published' ? 'primary' : 'secondary'}
          onClick={() => setTab('published')}
        >
          Published Feedback ({publishedSubs.length})
        </Button>
        <Button
          size="sm"
          variant={tab === 'performance' ? 'primary' : 'secondary'}
          onClick={() => setTab('performance')}
        >
          Student Performance
        </Button>
      </div>

      {/* TAB 1: Interactive AI-Assisted Teacher Review Workbench */}
      {tab === 'review' && (
        <div className="ud-grid-2" style={{ alignItems: 'start' }}>
          <Card
            title="Submissions Queue (DEMO)"
            subtitle="Select a submission to inspect AI-assisted evaluation, uncertain OCR flags, and publish feedback."
          >
            <div style={{ display: 'grid', gap: '0.75rem' }}>
              {state.submissions.map((sub) => {
                const isSelected = selectedSub?.id === sub.id;
                return (
                  <button
                    key={sub.id}
                    type="button"
                    onClick={() => setSelectedSubId(sub.id)}
                    style={{
                      textAlign: 'left',
                      padding: '0.9rem 1rem',
                      borderRadius: '14px',
                      border: isSelected
                        ? '2px solid #2563eb'
                        : '1px solid var(--color-border)',
                      background: isSelected
                        ? 'rgba(37, 99, 235, 0.08)'
                        : 'var(--color-surface)',
                      cursor: 'pointer',
                      color: 'inherit',
                      font: 'inherit',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: '0.5rem', flexWrap: 'wrap' }}>
                      <strong>
                        {sub.studentName} (Roll #{sub.studentRoll})
                      </strong>
                      <Badge
                        variant={sub.status === 'published' ? 'success' : 'warning'}
                        size="sm"
                      >
                        {sub.status === 'published' ? 'Published' : 'Pending Review'}
                      </Badge>
                    </div>
                    <div style={{ fontSize: '0.86rem', marginTop: '0.25rem' }}>
                      {sub.assignmentTitle}
                    </div>
                    <div
                      style={{
                        display: 'flex',
                        gap: '0.6rem',
                        flexWrap: 'wrap',
                        marginTop: '0.4rem',
                        fontSize: '0.78rem',
                        color: 'var(--color-text-muted)',
                      }}
                    >
                      <span>AI Suggested: {sub.aiSuggestedTotal}/{sub.totalMaxMarks}</span>
                      {sub.uncertainOcrCount > 0 && (
                        <Badge variant="warning" size="sm">
                          {sub.uncertainOcrCount} Uncertain OCR
                        </Badge>
                      )}
                      {sub.teacherFinalTotal !== null && (
                        <Badge variant="success" size="sm">
                          Final: {sub.teacherFinalTotal}/{sub.totalMaxMarks}
                        </Badge>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          </Card>

          {selectedSub && (
            <Card
              title={`Review: ${selectedSub.studentName} — ${selectedSub.assignmentTitle}`}
              subtitle={`Submitted ${selectedSub.submittedAt} · AI assists, Sita Sharma approves final marks.`}
            >
              <div style={{ display: 'grid', gap: '1rem' }}>
                {selectedSub.questions.map((q) => (
                  <div
                    key={q.id}
                    style={{
                      padding: '0.95rem',
                      borderRadius: '14px',
                      border:
                        q.ocrConfidence === 'uncertain'
                          ? '1px solid var(--color-warning-border)'
                          : '1px solid var(--color-border)',
                      background:
                        q.ocrConfidence === 'uncertain'
                          ? 'var(--color-warning-bg)'
                          : 'var(--color-surface-hover)',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: '0.5rem', flexWrap: 'wrap' }}>
                      <strong>
                        {q.questionNumber}: {q.prompt}
                      </strong>
                      <div style={{ display: 'flex', gap: '0.4rem', alignItems: 'center' }}>
                        {q.ocrConfidence === 'uncertain' ? (
                          <Badge variant="warning" size="sm">Uncertain OCR</Badge>
                        ) : (
                          <Badge variant="success" size="sm">OCR Verified</Badge>
                        )}
                        <Badge variant="default" size="sm">
                          AI: {q.aiSuggestedMarks}/{q.maxMarks}
                        </Badge>
                      </div>
                    </div>

                    <div style={{ marginTop: '0.55rem', fontSize: '0.84rem' }}>
                      <strong>Extracted Student Work:</strong>{' '}
                      <code>{q.studentTranscription}</code>
                    </div>

                    {q.ocrNote && (
                      <div
                        style={{
                          marginTop: '0.45rem',
                          fontSize: '0.82rem',
                          color: 'var(--color-warning-text)',
                          display: 'flex',
                          justifyContent: 'space-between',
                          alignItems: 'center',
                          gap: '0.5rem',
                          flexWrap: 'wrap',
                        }}
                      >
                        <span>{q.ocrNote}</span>
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() =>
                            updateDemoQuestionReview(selectedSub.id, q.id, {
                              teacherMarks: q.teacherMarks,
                              teacherCorrection: q.teacherCorrection,
                              confirmOcr: true,
                            })
                          }
                        >
                          Confirm OCR Reading
                        </Button>
                      </div>
                    )}

                    <div style={{ marginTop: '0.45rem', fontSize: '0.83rem', color: 'var(--color-text-muted)' }}>
                      <strong>AI Observation:</strong> {q.aiObservation}
                    </div>

                    <div
                      style={{
                        marginTop: '0.65rem',
                        display: 'grid',
                        gridTemplateColumns: '120px 1fr',
                        gap: '0.6rem',
                        alignItems: 'center',
                      }}
                    >
                      <label style={{ fontSize: '0.8rem', fontWeight: 600 }}>
                        Teacher Marks
                        <input
                          type="number"
                          min={0}
                          max={q.maxMarks}
                          value={q.teacherMarks}
                          onChange={(e) =>
                            updateDemoQuestionReview(selectedSub.id, q.id, {
                              teacherMarks: Number(e.target.value),
                              teacherCorrection: q.teacherCorrection,
                            })
                          }
                          className="nm-input__field"
                          style={{ marginTop: '0.25rem' }}
                        />
                      </label>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600 }}>
                        Question Correction / Comment
                        <input
                          type="text"
                          value={q.teacherCorrection}
                          onChange={(e) =>
                            updateDemoQuestionReview(selectedSub.id, q.id, {
                              teacherMarks: q.teacherMarks,
                              teacherCorrection: e.target.value,
                            })
                          }
                          className="nm-input__field"
                          style={{ marginTop: '0.25rem' }}
                        />
                      </label>
                    </div>
                  </div>
                ))}

                <div>
                  <label
                    htmlFor="ud-teacher-feedback"
                    style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.35rem' }}
                  >
                    Overall Teacher Feedback (visible to Student &amp; Guardian after publishing)
                  </label>
                  <textarea
                    id="ud-teacher-feedback"
                    rows={3}
                    className="nm-textarea"
                    value={feedbackDraft}
                    onChange={(e) => setFeedbackDraft(e.target.value)}
                  />
                </div>

                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: '0.75rem',
                    paddingTop: '0.65rem',
                    borderTop: '1px solid var(--color-border-subtle)',
                  }}
                >
                  <div style={{ fontSize: '0.92rem' }}>
                    <strong>Final Total: </strong>
                    {selectedSub.questions.reduce((acc, q) => acc + q.teacherMarks, 0)} /{' '}
                    {selectedSub.totalMaxMarks}
                  </div>
                  <Button
                    variant="primary"
                    onClick={() => publishDemoFeedback(selectedSub.id, feedbackDraft)}
                  >
                    {selectedSub.status === 'published'
                      ? 'Update Published Feedback (DEMO)'
                      : 'Approve & Publish Feedback (DEMO)'}
                  </Button>
                </div>
              </div>
            </Card>
          )}
        </div>
      )}

      {/* TAB 2: Assignments List */}
      {tab === 'assignments' && (
        <Card
          title="Grade 10 - Section A Assignments (DEMO)"
          subtitle="All assignment submission counts stay synchronized with the Student, Guardian, and Admin portals."
        >
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Assignment</th>
                  <th>Subject</th>
                  <th>Deadline</th>
                  <th>Submitted</th>
                  <th>Reviewed</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {state.assignments.map((a) => (
                  <tr key={a.id}>
                    <td>
                      <strong>{a.title}</strong>
                      <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
                        {a.maxMarks} marks
                      </div>
                    </td>
                    <td>{a.subject}</td>
                    <td>{a.dueLabel}</td>
                    <td>
                      {a.submittedCount} / {a.totalStudents}
                    </td>
                    <td>
                      {a.reviewedCount} / {a.submittedCount}
                    </td>
                    <td>
                      <Badge variant={a.status === 'completed' ? 'success' : 'default'} size="sm">
                        {a.status === 'completed' ? 'Completed' : 'Active'}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* TAB 3: Create Demo Assignment */}
      {tab === 'create' && (
        <Card
          title="Create Demo Assignment (Simulated)"
          subtitle="Creates an in-memory assignment for Grade 10-A and logs a simulated guardian notification."
        >
          <form onSubmit={handleCreateAssignment} style={{ display: 'grid', gap: '0.9rem', maxWidth: '620px' }}>
            <div>
              <label htmlFor="ud-asg-title" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.3rem' }}>
                Assignment Title *
              </label>
              <input
                id="ud-asg-title"
                className="nm-input__field"
                placeholder="e.g. Sets & Venn Diagrams Practice Set"
                value={asgTitle}
                onChange={(e) => setAsgTitle(e.target.value)}
                required
              />
            </div>

            <div className="ud-grid-3">
              <div>
                <label htmlFor="ud-asg-subj" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.3rem' }}>
                  Subject
                </label>
                <input
                  id="ud-asg-subj"
                  className="nm-input__field"
                  value={asgSubject}
                  onChange={(e) => setAsgSubject(e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="ud-asg-due" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.3rem' }}>
                  Due Date
                </label>
                <input
                  id="ud-asg-due"
                  type="date"
                  className="nm-input__field"
                  value={asgDueDate}
                  onChange={(e) => setAsgDueDate(e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="ud-asg-marks" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.3rem' }}>
                  Max Marks
                </label>
                <input
                  id="ud-asg-marks"
                  type="number"
                  min={5}
                  max={100}
                  className="nm-input__field"
                  value={asgMaxMarks}
                  onChange={(e) => setAsgMaxMarks(e.target.value)}
                />
              </div>
            </div>

            <div>
              <label htmlFor="ud-asg-desc" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.3rem' }}>
                Instructions for Students
              </label>
              <textarea
                id="ud-asg-desc"
                rows={3}
                className="nm-textarea"
                placeholder="Write clear step-by-step instructions..."
                value={asgDesc}
                onChange={(e) => setAsgDesc(e.target.value)}
              />
            </div>

            <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
              <Button type="submit" variant="primary">
                Publish Demo Assignment
              </Button>
              <Button type="button" variant="secondary" onClick={() => setTab('assignments')}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* TAB 4: Published Feedback */}
      {tab === 'published' && (
        <Card
          title="Published Feedback (DEMO)"
          subtitle="Approved results already visible in Student and Guardian Portals."
        >
          <div style={{ display: 'grid', gap: '0.85rem' }}>
            {publishedSubs.map((sub) => (
              <div
                key={sub.id}
                style={{
                  padding: '1rem',
                  borderRadius: '14px',
                  border: '1px solid var(--color-border)',
                  background: 'var(--color-surface-hover)',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
                  <strong>
                    {sub.studentName} &middot; {sub.assignmentTitle}
                  </strong>
                  <Badge variant="success" size="sm">
                    {sub.teacherFinalTotal}/{sub.totalMaxMarks} Published
                  </Badge>
                </div>
                <p style={{ margin: '0.45rem 0 0', fontSize: '0.88rem', color: 'var(--color-text-muted)' }}>
                  &ldquo;{sub.teacherFeedback}&rdquo;
                </p>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* TAB 5: Student Performance Overview */}
      {tab === 'performance' && (
        <Card
          title="Grade 10 - Section A Student Performance (DEMO)"
          subtitle="Real-time overview of attendance, average scores, strengths, and focus areas."
        >
          <div className="nm-table-wrap">
            <table className="nm-table">
              <thead>
                <tr>
                  <th>Student</th>
                  <th>Roll</th>
                  <th>Attendance</th>
                  <th>Average</th>
                  <th>Strengths</th>
                  <th>Needs Practice</th>
                </tr>
              </thead>
              <tbody>
                {state.classRoster.map((st) => (
                  <tr key={st.id}>
                    <td><strong>{st.name}</strong></td>
                    <td>#{st.rollNo}</td>
                    <td>{st.attendancePercent}%</td>
                    <td><Badge variant="success" size="sm">{st.averagePercent}%</Badge></td>
                    <td>{st.strengths}</td>
                    <td>{st.focusArea}</td>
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
