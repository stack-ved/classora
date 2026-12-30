import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card } from '../../components/ui';
import { ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';
import type { AIEvaluationBundleResponse, AIQuestionEvaluationItem } from '../../types/api';

interface EditableQuestionState {
  approved: boolean;
  rejected: boolean;
  final_marks: string;
  teacher_feedback: string;
}

interface EditableOCRState {
  open: boolean;
  question_text: string;
  student_answer: string;
  working_steps_text: string;
}

function getEvaluationStateLabel(q: AIQuestionEvaluationItem): {
  label: string;
  variant: 'success' | 'warning' | 'default';
} {
  const state =
    q.evaluation_state ??
    (q.is_uncertain || q.status === 'unreadable' || q.status === 'needs_review'
      ? 'requires_review'
      : q.status === 'partially_correct'
        ? 'partially_evaluated'
        : 'evaluated');

  if (state === 'requires_review') {
    return { label: 'Requires Teacher Review', variant: 'warning' };
  }
  if (state === 'partially_evaluated') {
    return { label: 'Partially Evaluated', variant: 'default' };
  }
  return { label: 'Evaluated', variant: 'success' };
}

function getAnswerOutcomeLabel(q: AIQuestionEvaluationItem): {
  label: string;
  variant: 'success' | 'warning' | 'error' | 'default';
} {
  switch (q.status) {
    case 'correct':
      return { label: 'Answer Correct', variant: 'success' };
    case 'partially_correct':
      return { label: 'Partially Correct', variant: 'default' };
    case 'incorrect':
      return { label: 'Answer Incorrect', variant: 'error' };
    case 'unanswered':
      return { label: 'Unanswered', variant: 'default' };
    case 'unreadable':
      return { label: 'OCR Unreadable', variant: 'warning' };
    default:
      return { label: 'Uncertain — Needs Verification', variant: 'warning' };
  }
}

function getRubricSourceLabel(source?: AIQuestionEvaluationItem['rubric_source']): string {
  switch (source) {
    case 'teacher_rubric':
      return 'Teacher Rubric';
    case 'missing_criteria_needs_teacher_input':
      return 'Missing Marking Criteria — Teacher Input Needed';
    default:
      return 'Question Marks & Instructions';
  }
}

export default function TeacherAIReviewPage(): React.ReactElement | null {
  const { submissionId } = useParams<{ submissionId: string }>();
  const { actor } = useDemoAuth();

  const [bundle, setBundle] = useState<AIEvaluationBundleResponse | null>(null);
  const [docUrl, setDocUrl] = useState<string | null>(null);
  const [docType, setDocType] = useState<string>('');
  const [pageImageUrl, setPageImageUrl] = useState<string | null>(null);
  const [currentPage, setCurrentPage] = useState(1);
  const [viewMode, setViewMode] = useState<'page_image' | 'original'>('page_image');
  const [fitToScreen, setFitToScreen] = useState(true);
  const [zoom, setZoom] = useState(100);
  const [edits, setEdits] = useState<Record<string, EditableQuestionState>>({});
  const [ocrEdits, setOcrEdits] = useState<Record<string, EditableOCRState>>({});
  const [teacherComments, setTeacherComments] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const hydrateFromBundle = useCallback((data: AIEvaluationBundleResponse) => {
    setBundle(data);
    setTeacherComments(data.teacher_review?.teacher_comments || '');
    const initial: Record<string, EditableQuestionState> = {};
    const initialOcr: Record<string, EditableOCRState> = {};
    const overrides = data.teacher_review?.teacher_question_overrides || {};
    for (const q of data.ai_question_evaluations) {
      const ov = overrides[q.question_id];
      initial[q.question_id] = {
        approved: ov ? ov.approved : true,
        rejected: ov ? ov.rejected : false,
        final_marks: String(ov ? ov.final_marks : q.suggested_marks),
        teacher_feedback: ov ? ov.teacher_feedback : q.marking_reasoning,
      };
      initialOcr[q.question_id] = {
        open: q.status === 'unreadable' || q.status === 'needs_review' || q.is_uncertain,
        question_text: q.question_text,
        student_answer: q.student_answer_text || '',
        working_steps_text: (q.working_steps || []).join('\n'),
      };
    }
    setEdits(initial);
    setOcrEdits(initialOcr);
  }, []);

  const loadBundle = useCallback(async () => {
    if (!actor || !submissionId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await apiClient.getTeacherAIEvaluation(actor, submissionId);
      hydrateFromBundle(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load AI evaluation.');
    } finally {
      setLoading(false);
    }
  }, [actor, submissionId, hydrateFromBundle]);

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

  const updateOcrEdit = (
    q: AIQuestionEvaluationItem,
    patch: Partial<EditableOCRState>
  ) => {
    setOcrEdits((prev) => {
      const base: EditableOCRState = prev[q.question_id] ?? {
        open: true,
        question_text: q.question_text,
        student_answer: q.student_answer_text || '',
        working_steps_text: (q.working_steps || []).join('\n'),
      };
      return { ...prev, [q.question_id]: { ...base, ...patch } };
    });
  };

  const totalPages = Math.max(1, bundle?.extraction?.page_count ?? 1);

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

  useEffect(() => {
    if (!actor || !submissionId) return;
    let activePageUrl: string | null = null;
    apiClient
      .fetchSubmissionPageImage(actor, submissionId, currentPage)
      .then((res) => {
        activePageUrl = URL.createObjectURL(res.blob);
        setPageImageUrl(activePageUrl);
      })
      .catch(() => setPageImageUrl(null));
    return () => {
      if (activePageUrl) URL.revokeObjectURL(activePageUrl);
    };
  }, [actor, submissionId, currentPage]);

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
      hydrateFromBundle(updated);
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

  const handleReevaluate = async (singleQuestionId?: string) => {
    if (!actor || !submissionId || !bundle) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const targetQuestions = singleQuestionId
        ? bundle.ai_question_evaluations.filter((q) => q.question_id === singleQuestionId)
        : bundle.ai_question_evaluations;

      const ocrCorrections = targetQuestions
        .map((q) => {
          const ocr = ocrEdits[q.question_id];
          if (!ocr) return null;
          const steps = ocr.working_steps_text
            .split('\n')
            .map((s) => s.trim())
            .filter(Boolean);
          const origSteps = (q.working_steps || []).join('\n').trim();
          const changed =
            ocr.question_text.trim() !== q.question_text.trim() ||
            ocr.student_answer.trim() !== (q.student_answer_text || '').trim() ||
            ocr.working_steps_text.trim() !== origSteps ||
            Boolean(singleQuestionId);
          if (!changed) return null;
          return {
            question_id: q.question_id,
            corrected_question_text: ocr.question_text.trim() || q.question_text,
            corrected_student_answer: ocr.student_answer.trim(),
            corrected_working_steps: steps,
            mark_as_unanswered: !ocr.student_answer.trim() && steps.length === 0,
          };
        })
        .filter((x): x is NonNullable<typeof x> => x !== null);

      const res = await apiClient.requestAIReevaluation(actor, submissionId, {
        ocr_corrections: ocrCorrections,
        process_immediately: true,
      });
      if (res.bundle) {
        hydrateFromBundle(res.bundle);
        setNotice(
          ocrCorrections.length > 0
            ? `OCR corrections saved and re-evaluated (Attempt #${res.bundle.job.attempt_number}). Previous AI attempt remains preserved in audit history.`
            : `Re-evaluation completed (Attempt #${res.bundle.job.attempt_number}).`
        );
      } else {
        setNotice('AI re-evaluation queued. Refresh shortly to inspect the updated draft.');
        await loadBundle();
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Unable to re-evaluate submission.');
    } finally {
      setSaving(false);
    }
  };

  if (loading && !bundle) return <LoadingState message="Loading AI evaluation review workspace..." />;
  if (error && !bundle) return <ErrorBanner message={error} onRetry={() => void loadBundle()} />;
  if (!bundle) return null;

  const evaluatedCount = bundle.ai_question_evaluations.filter(
    (q) => !q.is_uncertain && q.status !== 'unreadable' && q.status !== 'needs_review' && q.status !== 'partially_correct'
  ).length;
  const partialCount = bundle.ai_question_evaluations.filter(
    (q) => !q.is_uncertain && q.status === 'partially_correct'
  ).length;
  const reviewCount = bundle.ai_question_evaluations.filter(
    (q) => q.is_uncertain || q.status === 'unreadable' || q.status === 'needs_review'
  ).length;

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>Smart Assignment Checking &mdash; Teacher Review</h1>
          <p>
            Submission <code>{bundle.job.submission_id}</code> &bull; Subject: {bundle.job.subject} &bull;{' '}
            Attempt #{bundle.job.attempt_number} &bull; Checking Status:{' '}
            <Badge variant="default" size="sm">{bundle.job.status.replace(/_/g, ' ')}</Badge>
          </p>
        </div>
        <div className="nm-actions">
          <Link to={`/teacher/assignments/${bundle.job.assignment_id}/class-report`}>
            <Button variant="secondary" size="sm">Class Progress</Button>
          </Link>
          <Button variant="secondary" size="sm" disabled={saving} onClick={() => void handleReevaluate()}>
            Save OCR Edits &amp; Recheck All
          </Button>
        </div>
      </div>

      {error && <ErrorBanner message={error} />}
      {notice && <InfoBanner title="Review Updated" message={notice} />}

      <div className="nm-grid nm-grid--2" style={{ alignItems: 'start', gap: 'var(--space-6)' }}>
        {/* LEFT PANEL: Original Student Submission (Sticky for side-by-side OCR verification) */}
        <div style={{ position: 'sticky', top: 'var(--space-4)' }}>
          <Card
            title="Original Student Submission"
            subtitle={
              totalPages > 1
                ? `Page ${currentPage} of ${totalPages} • Inspect handwritten or printed work directly beside extracted answers.`
                : 'Inspect handwritten or printed work directly beside extracted answers.'
            }
          >
            <div className="nm-actions" style={{ marginBottom: 'var(--space-3)', flexWrap: 'wrap' }}>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  setFitToScreen(false);
                  setZoom((z) => Math.max(50, z - 15));
                }}
              >
                Zoom -
              </Button>
              <span style={{ fontSize: '0.85rem' }}>{fitToScreen ? 'Fit' : `${zoom}%`}</span>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  setFitToScreen(false);
                  setZoom((z) => Math.min(220, z + 15));
                }}
              >
                Zoom +
              </Button>
              <Button
                size="sm"
                variant={fitToScreen ? 'primary' : 'secondary'}
                onClick={() => {
                  setFitToScreen(true);
                  setZoom(100);
                }}
              >
                Fit to Screen
              </Button>
              {docUrl && docType === 'application/pdf' && (
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => setViewMode((m) => (m === 'page_image' ? 'original' : 'page_image'))}
                >
                  {viewMode === 'page_image' ? 'View Original PDF' : 'View as Images'}
                </Button>
              )}
              {docUrl && (
                <a href={docUrl} target="_blank" rel="noopener noreferrer">
                  <Button size="sm" variant="secondary">Open Original</Button>
                </a>
              )}
            </div>

            {totalPages > 1 && viewMode === 'page_image' && (
              <div
                className="nm-actions"
                style={{ marginBottom: 'var(--space-3)', justifyContent: 'space-between' }}
              >
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={currentPage <= 1}
                  onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                >
                  ← Previous Page
                </Button>
                <span style={{ fontSize: '0.85rem', fontWeight: 600 }}>
                  Page {currentPage} / {totalPages}
                </span>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={currentPage >= totalPages}
                  onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                >
                  Next Page →
                </Button>
              </div>
            )}

            {viewMode === 'original' && docUrl && docType === 'application/pdf' ? (
              <iframe
                src={docUrl}
                title="Student Submission PDF"
                style={{ width: '100%', height: '680px', border: '1px solid var(--color-border)', borderRadius: '10px' }}
              />
            ) : pageImageUrl || (docUrl && docType !== 'application/pdf') ? (
              <div
                style={{
                  overflow: 'auto',
                  maxHeight: '680px',
                  border: '1px solid var(--color-border)',
                  borderRadius: '10px',
                  padding: '0.5rem',
                  background: 'rgba(2, 6, 23, 0.4)',
                }}
              >
                <img
                  src={pageImageUrl || docUrl || ''}
                  alt={`Student submission page ${currentPage}`}
                  style={{
                    width: fitToScreen ? '100%' : `${zoom}%`,
                    height: 'auto',
                    display: 'block',
                    borderRadius: '8px',
                  }}
                />
              </div>
            ) : docUrl ? (
              <iframe
                src={docUrl}
                title="Student Submission Document"
                style={{ width: '100%', height: '680px', border: '1px solid var(--color-border)', borderRadius: '10px' }}
              />
            ) : (
              <p className="nm-muted">Original submission preview unavailable.</p>
            )}
          </Card>
        </div>

        {/* RIGHT PANEL: Per-Question AI Evaluation, OCR Correction & Teacher Controls */}
        <div style={{ display: 'grid', gap: 'var(--space-4)' }}>
          {bundle.ai_feedback_report && (
            <Card
              title="Per-Question Evaluation Summary"
              subtitle="Readable questions are evaluated independently. Only uncertain or unreadable questions require manual review."
            >
              <div style={{ display: 'flex', gap: 'var(--space-4)', flexWrap: 'wrap', fontSize: '0.9rem', marginBottom: '0.5rem' }}>
                <span>
                  <strong>AI Suggested:</strong> {bundle.ai_feedback_report.overview.suggested_marks} /{' '}
                  {bundle.ai_feedback_report.overview.total_possible_marks} ({bundle.ai_feedback_report.overview.percentage}%)
                </span>
                <Badge variant="success" size="sm">Evaluated: {evaluatedCount}</Badge>
                <Badge variant="default" size="sm">Partially Evaluated: {partialCount}</Badge>
                <Badge variant={reviewCount > 0 ? 'warning' : 'success'} size="sm">
                  Requires Review: {reviewCount}
                </Badge>
              </div>
              <p className="nm-muted" style={{ margin: 0, fontSize: '0.82rem' }}>
                Note: <strong>SymPy Checked</strong> means deterministic symbolic math verification ran &mdash; it is separate from whether the student&apos;s answer is correct. Mathematical uncertainty is never treated as proof of an incorrect answer.
              </p>
            </Card>
          )}

          {bundle.ai_question_evaluations.map((q) => {
            const st = edits[q.question_id];
            const ocr = ocrEdits[q.question_id];
            const evalState = getEvaluationStateLabel(q);
            const outcome = getAnswerOutcomeLabel(q);
            const sympyChecked = q.sympy_checked ?? q.math_verified;
            const rubricLabel = getRubricSourceLabel(q.rubric_source);

            return (
              <Card
                key={q.eval_id}
                title={`Question ${q.question_number} (${q.max_marks} marks)`}
                subtitle={q.question_text}
              >
                <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.75rem' }}>
                  <Badge variant={evalState.variant} size="sm">{evalState.label}</Badge>
                  <Badge variant={outcome.variant} size="sm">{outcome.label}</Badge>
                  {sympyChecked ? (
                    <Badge variant="default" size="sm">SymPy Checked</Badge>
                  ) : q.status !== 'unanswered' ? (
                    <Badge variant="warning" size="sm">SymPy Not Verified</Badge>
                  ) : null}
                  {q.teacher_corrected_ocr && (
                    <Badge variant="success" size="sm">Teacher OCR Corrected</Badge>
                  )}
                  <Badge
                    variant={q.rubric_source === 'missing_criteria_needs_teacher_input' ? 'warning' : 'default'}
                    size="sm"
                  >
                    Rubric: {rubricLabel}
                  </Badge>
                  {typeof q.ocr_confidence === 'number' && (
                    <Badge variant="default" size="sm">
                      OCR Confidence: {Math.round(q.ocr_confidence * 100)}%
                    </Badge>
                  )}
                </div>

                {(q.is_uncertain || q.uncertainty_reason || q.status === 'unreadable' || q.status === 'needs_review') && (
                  <div style={{ marginBottom: '0.75rem' }}>
                    <InfoBanner
                      tone="warning"
                      title="Why This Question Requires Teacher Review"
                      message={
                        q.uncertainty_reason ||
                        q.math_verification_notes ||
                        'OCR or mathematical verification was uncertain for this question. Inspect the original document, edit extracted text if needed, or enter your confirmed marks directly.'
                      }
                    />
                  </div>
                )}

                <div style={{ marginBottom: '0.75rem', fontSize: '0.88rem', display: 'grid', gap: '0.3rem' }}>
                  <div>
                    <strong>Extracted Student Answer:</strong> {q.student_answer_text || '(Unanswered / Empty)'}
                  </div>
                  {q.working_steps && q.working_steps.length > 0 && (
                    <div>
                      <strong>Extracted Working Steps:</strong>{' '}
                      <span>{q.working_steps.join('  →  ')}</span>
                    </div>
                  )}
                  {q.marking_reasoning && (
                    <div>
                      <strong>AI Marking Reasoning:</strong> {q.marking_reasoning}
                    </div>
                  )}
                  {q.math_verification_notes && (
                    <div className="nm-muted" style={{ fontSize: '0.82rem' }}>
                      <strong>SymPy Verification Notes:</strong> {q.math_verification_notes}
                    </div>
                  )}
                </div>

                {/* Inline OCR Correction Panel */}
                <div style={{ marginBottom: '0.75rem' }}>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => updateOcrEdit(q, { open: !(ocr?.open ?? false) })}
                  >
                    {ocr?.open ? 'Hide OCR Text Editor' : 'Edit Extracted OCR Text & Re-evaluate'}
                  </Button>

                  {ocr?.open && (
                    <div
                      style={{
                        marginTop: '0.6rem',
                        padding: '0.75rem',
                        borderRadius: '10px',
                        border: '1px solid var(--color-border)',
                        background: 'rgba(15, 23, 42, 0.35)',
                        display: 'grid',
                        gap: '0.5rem',
                      }}
                    >
                      <label style={{ fontSize: '0.82rem' }}>
                        <strong>Question Text (edit if OCR misread the prompt):</strong>
                        <input
                          type="text"
                          className="nm-input__field"
                          value={ocr.question_text}
                          onChange={(e) => updateOcrEdit(q, { question_text: e.target.value })}
                          style={{ marginTop: '0.25rem' }}
                        />
                      </label>
                      <label style={{ fontSize: '0.82rem' }}>
                        <strong>Corrected Student Answer:</strong>
                        <input
                          type="text"
                          className="nm-input__field"
                          placeholder="Enter the student's actual final answer from the original scan..."
                          value={ocr.student_answer}
                          onChange={(e) => updateOcrEdit(q, { student_answer: e.target.value })}
                          style={{ marginTop: '0.25rem' }}
                        />
                      </label>
                      <label style={{ fontSize: '0.82rem' }}>
                        <strong>Corrected Working Steps (one step per line):</strong>
                        <textarea
                          className="nm-input__field"
                          rows={3}
                          placeholder={'e.g.\n2x = 10\nx = 10 / 2\nx = 5'}
                          value={ocr.working_steps_text}
                          onChange={(e) => updateOcrEdit(q, { working_steps_text: e.target.value })}
                          style={{ marginTop: '0.25rem' }}
                        />
                      </label>
                      <div className="nm-actions">
                        <Button
                          type="button"
                          variant="primary"
                          size="sm"
                          disabled={saving}
                          onClick={() => void handleReevaluate(q.question_id)}
                        >
                          Save OCR Correction &amp; Re-evaluate Question
                        </Button>
                      </div>
                    </div>
                  )}
                </div>

                {q.mistake_diagnosis && (
                  <div style={{ padding: '0.75rem', borderRadius: '10px', background: 'rgba(15, 82, 186, 0.08)', marginBottom: '0.75rem', fontSize: '0.85rem', display: 'grid', gap: '0.35rem' }}>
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
                      Teacher Marks (AI suggested {q.suggested_marks} / max {q.max_marks}):{' '}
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
