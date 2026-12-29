import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card } from '../../components/ui';
import { ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';
import type { AIEvaluationBundleResponse } from '../../types/api';

interface EditableQuestionState {
  approved: boolean;
  rejected: boolean;
  final_marks: string;
  teacher_feedback: string;
}

export default function TeacherAIReviewPage(): React.ReactElement | null {
  const { submissionId } = useParams<{ submissionId: string }>();
  const { actor } = useDemoAuth();

  const [bundle, setBundle] = useState<AIEvaluationBundleResponse | null>(null);
  const [docUrl, setDocUrl] = useState<string | null>(null);
  const [docType, setDocType] = useState<string>('');
  const [zoom, setZoom] = useState(100);
  const [edits, setEdits] = useState<Record<string, EditableQuestionState>>({});
  const [teacherComments, setTeacherComments] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadBundle = useCallback(async () => {
    if (!actor || !submissionId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await apiClient.getTeacherAIEvaluation(actor, submissionId);
      setBundle(data);
      setTeacherComments(data.teacher_review?.teacher_comments || '');
      const initial: Record<string, EditableQuestionState> = {};
      const overrides = data.teacher_review?.teacher_question_overrides || {};
      for (const q of data.ai_question_evaluations) {
        const ov = overrides[q.question_id];
        initial[q.question_id] = {
          approved: ov ? ov.approved : true,
          rejected: ov ? ov.rejected : false,
          final_marks: String(ov ? ov.final_marks : q.suggested_marks),
          teacher_feedback: ov ? ov.teacher_feedback : q.marking_reasoning,
        };
      }
      setEdits(initial);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load AI evaluation.');
    } finally {
      setLoading(false);
    }
  }, [actor, submissionId]);

  useEffect(() => {
    void loadBundle();
  }, [loadBundle]);

  const updateEdit = (
    questionId: string,
    defaultMarks: number,
    defaultFeedback: string,
    patch: Partial<EditableQuestionState>
  ) => {
    setEdits((prev) => {
      const base: EditableQuestionState = prev[questionId] ?? {
        approved: true,
        rejected: false,
        final_marks: String(defaultMarks),
        teacher_feedback: defaultFeedback,
      };
      return { ...prev, [questionId]: { ...base, ...patch } };
    });
  };

  useEffect(() => {
    if (!actor || !submissionId) return;
    let activeUrl: string | null = null;
    apiClient
      .fetchDocumentBlob(actor, submissionId, true)
      .then((res) => {
        setDocType(res.contentType || res.blob.type);
        activeUrl = URL.createObjectURL(res.blob);
        setDocUrl(activeUrl);
      })
      .catch(() => setDocUrl(null));
    return () => {
      if (activeUrl) URL.revokeObjectURL(activeUrl);
    };
  }, [actor, submissionId]);

  const handleAction = async (action: 'save_draft' | 'approve' | 'reject' | 'publish') => {
    if (!actor || !submissionId || !bundle) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const overrides = bundle.ai_question_evaluations.map((q) => {
        const e = edits[q.question_id];
        const parsed = Math.max(0, Math.min(q.max_marks, Number(e?.final_marks ?? q.suggested_marks) || 0));
        return {
          question_id: q.question_id,
          approved: e ? e.approved : true,
          rejected: e ? e.rejected : false,
          final_marks: parsed,
          teacher_feedback: e?.teacher_feedback ?? '',
        };
      });
      const updated = await apiClient.submitTeacherAIReview(actor, submissionId, {
        question_overrides: overrides,
        teacher_comments: teacherComments,
        review_action: action,
      });
      setBundle(updated);
      if (action === 'publish') {
        const gMsg = updated.guardian_email_notification?.sent
          ? ' Guardian email notification sent.'
          : '';
        setNotice(`Approved feedback published to student.${gMsg}`);
      } else {
        setNotice(`Teacher review updated (${action.replace('_', ' ')}).`);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to save teacher review.');
    } finally {
      setSaving(false);
    }
  };

  const handleReevaluate = async () => {
    if (!actor || !submissionId) return;
    setSaving(true);
    setError(null);
    try {
      await apiClient.requestAIReevaluation(actor, submissionId);
      setNotice('AI re-evaluation queued. Refresh shortly to inspect the updated draft.');
      await loadBundle();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Unable to queue re-evaluation.');
    } finally {
      setSaving(false);
    }
  };

  if (loading && !bundle) return <LoadingState message="Loading AI evaluation review workspace..." />;
  if (error && !bundle) return <ErrorBanner message={error} onRetry={() => void loadBundle()} />;
  if (!bundle) return null;

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>Smart Assignment Checking &mdash; Teacher Review</h1>
          <p>
            Submission <code>{bundle.job.submission_id}</code> &bull; Subject: {bundle.job.subject} &bull;{' '}
            Checking Status: <Badge variant="default" size="sm">{bundle.job.status.replace(/_/g, ' ')}</Badge>
          </p>
        </div>
        <div className="nm-actions">
          <Link to={`/teacher/assignments/${bundle.job.assignment_id}/class-report`}>
            <Button variant="secondary" size="sm">Class Progress</Button>
          </Link>
          <Button variant="secondary" size="sm" disabled={saving} onClick={() => void handleReevaluate()}>
            Recheck with AI
          </Button>
        </div>
      </div>

      {error && <ErrorBanner message={error} />}
      {notice && <InfoBanner title="Review Saved" message={notice} />}

      <div className="nm-grid nm-grid--2" style={{ alignItems: 'start', gap: 'var(--space-6)' }}>
        {/* LEFT PANEL: Original Student Submission */}
        <Card title="Original Student Submission" subtitle="Inspect handwritten/printed work directly.">
          <div className="nm-actions" style={{ marginBottom: 'var(--space-3)' }}>
            <Button size="sm" variant="secondary" onClick={() => setZoom((z) => Math.max(50, z - 15))}>
              Zoom -
            </Button>
            <span style={{ fontSize: '0.85rem' }}>{zoom}%</span>
            <Button size="sm" variant="secondary" onClick={() => setZoom((z) => Math.min(200, z + 15))}>
              Zoom +
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setZoom(100)}>
              Reset
            </Button>
          </div>
          {docUrl ? (
            docType === 'application/pdf' ? (
              <iframe
                src={docUrl}
                title="Student Submission PDF"
                style={{ width: '100%', height: '680px', border: '1px solid var(--color-border)', borderRadius: '10px' }}
              />
            ) : (
              <div style={{ overflow: 'auto', maxHeight: '680px', border: '1px solid var(--color-border)', borderRadius: '10px', padding: '0.5rem' }}>
                <img
                  src={docUrl}
                  alt="Student submission"
                  style={{ width: `${zoom}%`, display: 'block', borderRadius: '8px' }}
                />
              </div>
            )
          ) : (
            <p className="nm-muted">Original submission preview unavailable.</p>
          )}
        </Card>

        {/* RIGHT PANEL: AI Evaluation & Teacher Controls */}
        <div style={{ display: 'grid', gap: 'var(--space-4)' }}>
          {bundle.ai_feedback_report && (
            <Card title="Provisional AI Overview" subtitle="AI marks are provisional until you approve and publish.">
              <div style={{ display: 'flex', gap: 'var(--space-4)', flexWrap: 'wrap', fontSize: '0.9rem' }}>
                <span>
                  <strong>AI Suggested:</strong> {bundle.ai_feedback_report.overview.suggested_marks} /{' '}
                  {bundle.ai_feedback_report.overview.total_possible_marks} ({bundle.ai_feedback_report.overview.percentage}%)
                </span>
                <span>
                  <strong>Correct:</strong> {bundle.ai_feedback_report.overview.correct_count}
                </span>
                <span>
                  <strong>Partial:</strong> {bundle.ai_feedback_report.overview.partially_correct_count}
                </span>
                <span>
                  <strong>Incorrect:</strong> {bundle.ai_feedback_report.overview.incorrect_count}
                </span>
              </div>
            </Card>
          )}

          {bundle.ai_question_evaluations.map((q) => {
            const st = edits[q.question_id];
            return (
              <Card
                key={q.eval_id}
                title={`Question ${q.question_number} (${q.max_marks} marks)`}
                subtitle={q.question_text}
              >
                <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.75rem' }}>
                  <Badge variant={q.status === 'correct' ? 'success' : q.is_uncertain ? 'warning' : 'default'} size="sm">
                    {q.status.replace(/_/g, ' ')}
                  </Badge>
                  {q.math_verified && <Badge variant="success" size="sm">SymPy Checked</Badge>}
                  {q.is_uncertain && <Badge variant="warning" size="sm">Needs Teacher Review</Badge>}
                </div>

                <p style={{ margin: '0 0 0.5rem', fontSize: '0.88rem' }}>
                  <strong>Extracted Student Answer:</strong> {q.student_answer_text || '(Unanswered)'}
                </p>

                {q.mistake_diagnosis && (
                  <div style={{ padding: '0.75rem', borderRadius: '10px', background: 'rgba(15, 82, 186, 0.06)', marginBottom: '0.75rem', fontSize: '0.85rem', display: 'grid', gap: '0.35rem' }}>
                    {q.mistake_diagnosis.exact_incorrect_step && (
                      <div><strong>Exact Incorrect Step:</strong> {q.mistake_diagnosis.exact_incorrect_step}</div>
                    )}
                    {q.mistake_diagnosis.what_is_wrong && (
                      <div><strong>What is Wrong:</strong> {q.mistake_diagnosis.what_is_wrong}</div>
                    )}
                    {q.mistake_diagnosis.why_it_is_wrong && (
                      <div><strong>Why:</strong> {q.mistake_diagnosis.why_it_is_wrong}</div>
                    )}
                    <div><strong>Concept:</strong> {q.mistake_diagnosis.underlying_concept}</div>
                    <div><strong>Correct Answer:</strong> {q.mistake_diagnosis.correct_answer}</div>
                    {q.mistake_diagnosis.step_by_step_solution.length > 0 && (
                      <div>
                        <strong>Step-by-step Solution:</strong>
                        <ol style={{ margin: '0.25rem 0 0 1.25rem', padding: 0 }}>
                          {q.mistake_diagnosis.step_by_step_solution.map((step, i) => (
                            <li key={i}>{step}</li>
                          ))}
                        </ol>
                      </div>
                    )}
                    <div><strong>How to Avoid Next Time:</strong> {q.mistake_diagnosis.how_to_avoid_next_time}</div>
                  </div>
                )}

                <div style={{ display: 'grid', gap: '0.5rem' }}>
                  <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center', flexWrap: 'wrap' }}>
                    <label style={{ fontSize: '0.85rem' }}>
                      Teacher Marks (max {q.max_marks}):{' '}
                      <input
                        type="number"
                        step="0.5"
                        min="0"
                        max={q.max_marks}
                        className="nm-input__field"
                        style={{ width: '90px', display: 'inline-block' }}
                        value={st?.final_marks ?? String(q.suggested_marks)}
                        onChange={(e) =>
                          updateEdit(q.question_id, q.suggested_marks, q.marking_reasoning, {
                            final_marks: e.target.value,
                          })
                        }
                      />
                    </label>
                    <label style={{ fontSize: '0.85rem' }}>
                      <input
                        type="checkbox"
                        checked={st?.approved ?? true}
                        onChange={(e) =>
                          updateEdit(q.question_id, q.suggested_marks, q.marking_reasoning, {
                            approved: e.target.checked,
                            ...(e.target.checked ? { rejected: false } : {}),
                          })
                        }
                      />{' '}
                      Approve Question
                    </label>
                    <label style={{ fontSize: '0.85rem' }}>
                      <input
                        type="checkbox"
                        checked={st?.rejected ?? false}
                        onChange={(e) =>
                          updateEdit(q.question_id, q.suggested_marks, q.marking_reasoning, {
                            rejected: e.target.checked,
                            ...(e.target.checked ? { approved: false } : {}),
                          })
                        }
                      />{' '}
                      Reject AI Result
                    </label>
                  </div>
                  <textarea
                    className="nm-input__field"
                    rows={2}
                    placeholder="Edit or rewrite teacher feedback for this question..."
                    value={st?.teacher_feedback ?? ''}
                    onChange={(e) =>
                      updateEdit(q.question_id, q.suggested_marks, q.marking_reasoning, {
                        teacher_feedback: e.target.value,
                      })
                    }
                  />
                </div>
              </Card>
            );
          })}

          <Card title="Teacher Final Decision & Publication">
            <textarea
              className="nm-input__field"
              rows={3}
              placeholder="Add overall teacher comments for the student..."
              value={teacherComments}
              onChange={(e) => setTeacherComments(e.target.value)}
              style={{ marginBottom: 'var(--space-4)' }}
            />
            <div className="nm-actions" style={{ flexWrap: 'wrap' }}>
              <Button variant="secondary" size="sm" disabled={saving} onClick={() => void handleAction('save_draft')}>
                Save Draft
              </Button>
              <Button variant="secondary" size="sm" disabled={saving} onClick={() => void handleAction('reject')}>
                Reject AI Evaluation
              </Button>
              <Button variant="primary" size="sm" disabled={saving} onClick={() => void handleAction('approve')}>
                Approve Report
              </Button>
              <Button variant="primary" size="sm" disabled={saving} onClick={() => void handleAction('publish')}>
                Publish Approved Feedback
              </Button>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
