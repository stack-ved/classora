import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card, Input } from '../../components/ui';
import { ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';
import { SubmissionStatusBadge } from '../../components/common/StatusBadge';
import type {
  PersonalizedFeedbackDraft,
  TeacherReviewPackageResponse,
} from '../../types/api';

function linesToList(raw: string): string[] {
  return raw
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean);
}

function listToLines(items?: string[]): string {
  return (items || []).join('\n');
}

export default function TeacherReviewWorkspacePage(): React.ReactElement | null {
  const { submissionId } = useParams<{ submissionId: string }>();
  const { actor } = useDemoAuth();

  const [pkg, setPkg] = useState<TeacherReviewPackageResponse | null>(null);
  const [docUrl, setDocUrl] = useState<string | null>(null);
  const [docMime, setDocMime] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [actionBusy, setActionBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [marksByQuestion, setMarksByQuestion] = useState<Record<string, string>>({});
  const [feedback, setFeedback] = useState('');
  const [ocrOriginal, setOcrOriginal] = useState('');
  const [ocrCorrected, setOcrCorrected] = useState('');

  // Structured personalized feedback fields (seeded from real math evaluation evidence)
  const [strengthsText, setStrengthsText] = useState('');
  const [misconceptionsText, setMisconceptionsText] = useState('');
  const [incorrectStepsText, setIncorrectStepsText] = useState('');
  const [correctionsText, setCorrectionsText] = useState('');
  const [practiceTopicsText, setPracticeTopicsText] = useState('');

  const loadPackage = useCallback(async () => {
    if (!actor || !submissionId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await apiClient.getTeacherReviewPackage(actor, submissionId);
      setPkg(data);

      const initialMarks: Record<string, string> = {};
      for (const q of data.assignment.questions) {
        const existingAdj = data.submission.teacher_review?.question_adjustments.find(
          (a) => a.question_id === q.question_id
        );
        if (existingAdj) {
          initialMarks[q.question_id] = String(existingAdj.confirmed_marks);
        } else if (
          data.assignment.questions.length === 1 &&
          data.submission.provisional_evaluation?.provisional_awarded_marks != null
        ) {
          initialMarks[q.question_id] = String(
            data.submission.provisional_evaluation.provisional_awarded_marks
          );
        } else {
          initialMarks[q.question_id] = '0';
        }
      }
      setMarksByQuestion(initialMarks);
      setFeedback(data.submission.teacher_review?.teacher_feedback || '');

      const seedFeedback: PersonalizedFeedbackDraft | undefined =
        data.structured_feedback ?? data.analysis_evidence?.feedback_draft;
      if (seedFeedback) {
        setStrengthsText(listToLines(seedFeedback.strengths));
        setMisconceptionsText(listToLines(seedFeedback.misconceptions));
        setIncorrectStepsText(listToLines(seedFeedback.incorrect_steps));
        setCorrectionsText(listToLines(seedFeedback.suggested_corrections));
        setPracticeTopicsText(listToLines(seedFeedback.recommended_practice_topics));
      }

      if (data.original_document_stored) {
        try {
          const { blob, contentType } = await apiClient.fetchDocumentBlob(
            actor,
            submissionId,
            true
          );
          setDocMime(contentType);
          setDocUrl((prev) => {
            if (prev) URL.revokeObjectURL(prev);
            return URL.createObjectURL(blob);
          });
        } catch {
          setDocUrl(null);
        }
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load review workspace.');
    } finally {
      setLoading(false);
    }
  }, [actor, submissionId]);

  useEffect(() => {
    void loadPackage();
    return () => {
      setDocUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return null;
      });
    };
  }, [loadPackage]);

  if (loading) return <LoadingState message="Loading Mathematics Evaluation Workspace..." />;
  if (error && !pkg) return <ErrorBanner message={error} onRetry={() => void loadPackage()} />;
  if (!pkg || !actor || !submissionId) return null;

  const sub = pkg.submission;
  const evidence = pkg.analysis_evidence;

  const handleStartReview = async () => {
    setActionBusy(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await apiClient.startTeacherReview(actor, submissionId);
      setSuccessMsg('Review started. Verify extracted steps, confirm marks, and write feedback.');
      await loadPackage();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Could not start review.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleSaveReview = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionBusy(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const adjustments = pkg.assignment.questions.map((q) => {
        const val = Number(marksByQuestion[q.question_id] ?? '0');
        return {
          question_id: q.question_id,
          max_marks: q.max_marks,
          confirmed_marks: val,
        };
      });
      const total = adjustments.reduce((acc, item) => acc + item.confirmed_marks, 0);
      const ocrCorrections =
        ocrCorrected.trim().length > 0
          ? [
              {
                page_index: 0,
                page_number: 1,
                original_ocr_text: ocrOriginal.trim(),
                corrected_text: ocrCorrected.trim(),
              },
            ]
          : [];

      const structuredFeedback: PersonalizedFeedbackDraft = {
        strengths: linesToList(strengthsText),
        misconceptions: linesToList(misconceptionsText),
        incorrect_steps: linesToList(incorrectStepsText),
        suggested_corrections: linesToList(correctionsText),
        recommended_practice_topics: linesToList(practiceTopicsText),
      };

      await apiClient.submitTeacherReview(actor, submissionId, {
        ocr_corrections: ocrCorrections,
        question_adjustments: adjustments,
        confirmed_total_marks: Number(total.toFixed(4)),
        max_marks: pkg.assignment.total_max_marks,
        teacher_feedback: feedback.trim(),
        structured_feedback: structuredFeedback,
      });
      setSuccessMsg('Teacher review saved. Explicitly approve and publish when ready.');
      await loadPackage();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Could not save review.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleApprove = async () => {
    setActionBusy(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await apiClient.approveTeacherReview(actor, submissionId);
      setSuccessMsg('Review approved. Click Publish Feedback & Release Result to share with student.');
      await loadPackage();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Could not approve review.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleReopen = async () => {
    setActionBusy(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await apiClient.reopenTeacherReview(actor, submissionId);
      setSuccessMsg('Review reopened for revision. Approval cleared.');
      await loadPackage();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Could not reopen review.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleRelease = async () => {
    setActionBusy(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await apiClient.releaseTeacherResult(actor, submissionId);
      setSuccessMsg('Feedback published and confirmed result released to student.');
      await loadPackage();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Could not publish result.');
    } finally {
      setActionBusy(false);
    }
  };

  return (
    <div>
      <div className="nm-page-header">
        <div>
          <h1>Mathematics Evaluation Workspace: {pkg.assignment.title}</h1>
          <p>
            Submission <code>{sub.submission_id}</code> &bull; Student{' '}
            <strong>{pkg.student_name || sub.student_id}</strong>
            {pkg.student_code ? (
              <>
                {' '}
                (<code>{pkg.student_code}</code>)
              </>
            ) : null}
            {pkg.classroom_name ? <> &bull; {pkg.classroom_name}</> : null}
          </p>
        </div>
        <div className="nm-actions">
          <SubmissionStatusBadge status={sub.status} />
          <Link to={`/teacher/ai-review/${sub.submission_id}`}>
            <Button variant="primary" size="sm">Per-Question Smart Review</Button>
          </Link>
          <Link to="/teacher">
            <Button variant="secondary" size="sm">Back to Workbench</Button>
          </Link>
        </div>
      </div>

      {error && <ErrorBanner message={error} />}
      {successMsg && <InfoBanner tone="success" message={successMsg} />}

      <div className="nm-grid nm-grid--2">
        {/* Layer 1: Original Student Work (Immutable) */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
          <Card
            title="1. Original Student Work (Unmodified)"
            subtitle={`${sub.document_metadata.filename} (${sub.document_metadata.source_format.toUpperCase()}, ${sub.document_metadata.page_count} page)`}
          >
            {docUrl ? (
              docMime === 'application/pdf' ? (
                <iframe title="Original PDF" src={docUrl} className="nm-doc-preview" />
              ) : (
                <img src={docUrl} alt="Student uploaded work" className="nm-doc-preview" />
              )
            ) : (
              <InfoBanner tone="warning" message="Original document preview unavailable." />
            )}
            {docUrl && (
              <div style={{ marginTop: 'var(--space-3)' }}>
                <a href={docUrl} download={sub.document_metadata.filename}>
                  <Button variant="outline" size="sm">Download Original File</Button>
                </a>
              </div>
            )}
          </Card>

          {/* Layer 2: Extracted Mathematical Content (OCR) */}
          <Card
            title="2. Extracted Mathematical Content (OCR)"
            subtitle={`OCR Status: ${evidence?.ocr_status || 'unavailable'}`}
          >
            {evidence?.extracted_text ? (
              <pre
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: 'var(--text-xs)',
                  whiteSpace: 'pre-wrap',
                  padding: 'var(--space-3)',
                  backgroundColor: 'var(--color-surface-hover)',
                  borderRadius: 'var(--radius-md)',
                  border: '1px solid var(--color-border)',
                  margin: 0,
                }}
              >
                {evidence.extracted_text}
              </pre>
            ) : (
              <p style={{ fontSize: 'var(--text-sm)' }}>
                No OCR text extracted. Review the original document above and transcribe manually if
                needed.
              </p>
            )}
            {evidence && evidence.uncertain_items.length > 0 && (
              <div style={{ marginTop: 'var(--space-3)' }}>
                <InfoBanner
                  tone="warning"
                  title="Per-Question Review Notices"
                  message={`${evidence.uncertain_items.join(' • ')} Open Per-Question Smart Review to inspect readable questions independently, edit OCR text, and re-evaluate.`}
                />
              </div>
            )}
          </Card>
        </div>

        {/* Layer 3 & 4: AI Provisional Analysis + Teacher Review & Approval */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
          <Card
            title="3. AI Mathematical Analysis (Provisional Only)"
            subtitle="Grounded in symbolic SymPy step verification — never finalized without teacher approval."
          >
            {sub.provisional_evaluation ? (
              <div style={{ fontSize: 'var(--text-sm)' }}>
                <div className="nm-actions" style={{ marginBottom: 'var(--space-3)' }}>
                  <Badge variant="warning">Provisional Suggestion</Badge>
                  <span>
                    Suggested Marks:{' '}
                    <strong>
                      {sub.provisional_evaluation.provisional_awarded_marks ?? 'Manual review'}{' '}
                      / {sub.provisional_evaluation.max_marks}
                    </strong>
                  </span>
                </div>

                {evidence && evidence.step_transitions.length > 0 && (
                  <div style={{ marginBottom: 'var(--space-3)' }}>
                    <strong>Step-by-Step Reasoning:</strong>
                    <ul style={{ paddingLeft: 'var(--space-5)', marginTop: 'var(--space-1)' }}>
                      {evidence.step_transitions.map((st, idx) => (
                        <li key={idx} style={{ marginBottom: '4px' }}>
                          <code>{st.from_text}</code> → <code>{st.to_text}</code>{' '}
                          <Badge
                            variant={
                              st.status === 'valid'
                                ? 'success'
                                : st.status === 'invalid'
                                  ? 'error'
                                  : 'warning'
                            }
                            size="sm"
                          >
                            {st.status}
                          </Badge>{' '}
                          <span style={{ color: 'var(--color-text-muted)' }}>
                            {st.explanation}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {evidence && evidence.detected_mistakes.length > 0 && (
                  <div style={{ marginBottom: 'var(--space-3)' }}>
                    <strong>Detected Mistakes:</strong>
                    <ul style={{ paddingLeft: 'var(--space-5)', color: 'var(--color-error)' }}>
                      {evidence.detected_mistakes.map((m, idx) => (
                        <li key={idx}>{m}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {evidence && evidence.criterion_analyses.length > 0 && (
                  <div style={{ marginBottom: 'var(--space-3)' }}>
                    <strong>Rubric Criteria Breakdown:</strong>
                    <ul style={{ paddingLeft: 'var(--space-5)', marginTop: 'var(--space-1)' }}>
                      {evidence.criterion_analyses.map((cr) => (
                        <li key={cr.criterion_id}>
                          <strong>{cr.criterion_id}</strong> ({cr.status},{' '}
                          {cr.awarded_marks ?? '—'}/{cr.max_marks}): {cr.explanation}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {evidence?.classroom_intelligence && (
                  <div
                    style={{
                      marginTop: 'var(--space-3)',
                      paddingTop: 'var(--space-3)',
                      borderTop: '1px solid var(--color-border-subtle)',
                    }}
                  >
                    <div className="nm-actions" style={{ marginBottom: 'var(--space-2)' }}>
                      <Badge
                        variant={
                          evidence.classroom_intelligence.decision_state === 'READY_FOR_REVIEW'
                            ? 'success'
                            : 'warning'
                        }
                        size="sm"
                      >
                        {evidence.classroom_intelligence.decision_state.replace(/_/g, ' ')}
                      </Badge>
                      <Badge variant="neutral" size="sm">
                        {evidence.classroom_intelligence.marking_classification.replace(/_/g, ' ')}
                      </Badge>
                      {evidence.classroom_intelligence.alternative_method_detected && (
                        <Badge variant="success" size="sm">
                          Alternative Valid Method
                        </Badge>
                      )}
                      {evidence.classroom_intelligence.follow_through_valid && (
                        <Badge variant="default" size="sm">
                          Follow-Through Steps Valid
                        </Badge>
                      )}
                    </div>

                    <p style={{ fontSize: 'var(--text-xs)', marginBottom: 'var(--space-2)' }}>
                      <strong>Reasoning Assessment:</strong>{' '}
                      {evidence.classroom_intelligence.reasoning_assessment}
                    </p>
                    <p style={{ fontSize: 'var(--text-xs)', marginBottom: 'var(--space-2)' }}>
                      <strong>Partial-Credit Basis:</strong>{' '}
                      {evidence.classroom_intelligence.marks_explanation}
                    </p>

                    {evidence.classroom_intelligence.suspected_misconceptions.length > 0 && (
                      <div style={{ marginTop: 'var(--space-2)' }}>
                        <strong>Suspected Misconceptions &amp; Teaching Interventions:</strong>
                        {evidence.classroom_intelligence.suspected_misconceptions.map((m, i) => (
                          <div
                            key={`${m.misconception_code}-${i}`}
                            style={{
                              marginTop: 'var(--space-2)',
                              padding: 'var(--space-3)',
                              borderRadius: 'var(--radius-md)',
                              border: '1px solid var(--color-border)',
                              backgroundColor: 'var(--color-surface-hover)',
                              fontSize: 'var(--text-xs)',
                            }}
                          >
                            <div className="nm-actions" style={{ marginBottom: '4px' }}>
                              <strong>{m.label}</strong>
                              <Badge variant="warning" size="sm">
                                {m.evidence_status.replace(/_/g, ' ')}
                              </Badge>
                            </div>
                            <p style={{ marginBottom: '4px' }}>{m.explanation}</p>
                            {m.cited_evidence.length > 0 && (
                              <p style={{ marginBottom: '4px' }}>
                                <strong>Evidence:</strong>{' '}
                                <code>{m.cited_evidence.join(' | ')}</code>
                              </p>
                            )}
                            <p style={{ marginBottom: '2px' }}>
                              <strong>Intervention:</strong> {m.teaching_intervention}
                            </p>
                            <p style={{ margin: 0 }}>
                              <strong>Follow-up:</strong> {m.follow_up_activity}
                            </p>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            ) : (
              <p style={{ fontSize: 'var(--text-sm)' }}>
                Automated evaluation was unavailable; review the original document manually.
              </p>
            )}
          </Card>

          <Card
            title="4. Teacher Review, Personalized Feedback & Approval"
            subtitle="Teacher holds final authority over marks, personalized feedback, and publication."
          >
            {sub.status !== 'review_in_progress' &&
              sub.status !== 'reviewed' &&
              sub.status !== 'released' && (
                <Button
                  variant="primary"
                  disabled={actionBusy}
                  onClick={() => void handleStartReview()}
                >
                  Start Teacher Review
                </Button>
              )}

            {sub.status === 'review_in_progress' && (
              <form onSubmit={(e) => void handleSaveReview(e)}>
                {pkg.assignment.questions.map((q) => (
                  <Input
                    key={q.question_id}
                    id={`marks-${q.question_id}`}
                    label={`${q.question_id}: ${q.prompt} (Max ${q.max_marks})`}
                    type="number"
                    step="0.5"
                    min="0"
                    max={q.max_marks}
                    value={marksByQuestion[q.question_id] ?? '0'}
                    onChange={(e) =>
                      setMarksByQuestion((prev) => ({
                        ...prev,
                        [q.question_id]: e.target.value,
                      }))
                    }
                    required
                  />
                ))}

                <div className="nm-grid nm-grid--2">
                  <Input
                    id="ocr-original"
                    label="OCR Original Text (Optional)"
                    value={ocrOriginal}
                    onChange={(e) => setOcrOriginal(e.target.value)}
                    placeholder="e.g. 2x = b"
                  />
                  <Input
                    id="ocr-corrected"
                    label="Teacher OCR Correction (Optional)"
                    value={ocrCorrected}
                    onChange={(e) => setOcrCorrected(e.target.value)}
                    placeholder="e.g. 2x = 6"
                  />
                </div>

                <div className="nm-input-group">
                  <label className="nm-input__label" htmlFor="fb-strengths">
                    Student Strengths (one per line)
                  </label>
                  <textarea
                    id="fb-strengths"
                    className="nm-textarea"
                    rows={2}
                    value={strengthsText}
                    onChange={(e) => setStrengthsText(e.target.value)}
                  />
                </div>

                <div className="nm-input-group">
                  <label className="nm-input__label" htmlFor="fb-misconceptions">
                    Identified Mathematical Misconceptions (one per line)
                  </label>
                  <textarea
                    id="fb-misconceptions"
                    className="nm-textarea"
                    rows={2}
                    value={misconceptionsText}
                    onChange={(e) => setMisconceptionsText(e.target.value)}
                  />
                </div>

                <div className="nm-input-group">
                  <label className="nm-input__label" htmlFor="fb-incorrect">
                    Incorrect Solution Steps (one per line)
                  </label>
                  <textarea
                    id="fb-incorrect"
                    className="nm-textarea"
                    rows={2}
                    value={incorrectStepsText}
                    onChange={(e) => setIncorrectStepsText(e.target.value)}
                  />
                </div>

                <div className="nm-input-group">
                  <label className="nm-input__label" htmlFor="fb-corrections">
                    Suggested Corrections (one per line)
                  </label>
                  <textarea
                    id="fb-corrections"
                    className="nm-textarea"
                    rows={2}
                    value={correctionsText}
                    onChange={(e) => setCorrectionsText(e.target.value)}
                  />
                </div>

                <div className="nm-input-group">
                  <label className="nm-input__label" htmlFor="fb-topics">
                    Recommended Practice Topics (one per line)
                  </label>
                  <textarea
                    id="fb-topics"
                    className="nm-textarea"
                    rows={2}
                    value={practiceTopicsText}
                    onChange={(e) => setPracticeTopicsText(e.target.value)}
                  />
                </div>

                <div className="nm-input-group">
                  <label className="nm-input__label" htmlFor="teacher-feedback">
                    Final Teacher Feedback for Student (Required)
                  </label>
                  <textarea
                    id="teacher-feedback"
                    className="nm-textarea"
                    rows={3}
                    value={feedback}
                    onChange={(e) => setFeedback(e.target.value)}
                    required
                  />
                </div>

                <Button type="submit" variant="primary" disabled={actionBusy}>
                  {actionBusy ? 'Saving...' : 'Save Confirmed Review'}
                </Button>
              </form>
            )}

            {sub.status === 'reviewed' && sub.teacher_review && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
                <p style={{ fontSize: 'var(--text-sm)' }}>
                  Confirmed Total:{' '}
                  <strong>
                    {sub.teacher_review.confirmed_total_marks} / {sub.teacher_review.max_marks}
                  </strong>
                  <br />
                  Feedback: {sub.teacher_review.teacher_feedback}
                </p>
                <div className="nm-actions">
                  {!sub.teacher_review.is_approved ? (
                    <Button
                      variant="primary"
                      disabled={actionBusy}
                      onClick={() => void handleApprove()}
                    >
                      Approve Review
                    </Button>
                  ) : (
                    <Button
                      variant="primary"
                      disabled={actionBusy}
                      onClick={() => void handleRelease()}
                    >
                      Publish Feedback &amp; Release Result
                    </Button>
                  )}
                  <Button
                    variant="secondary"
                    disabled={actionBusy}
                    onClick={() => void handleReopen()}
                  >
                    Reopen / Revise
                  </Button>
                </div>
              </div>
            )}

            {sub.status === 'released' && sub.teacher_review && (
              <InfoBanner
                tone="success"
                title="Feedback Published & Released to Student"
                message={`Final confirmed marks: ${sub.teacher_review.confirmed_total_marks} / ${sub.teacher_review.max_marks}. Feedback: ${sub.teacher_review.teacher_feedback}`}
              />
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
