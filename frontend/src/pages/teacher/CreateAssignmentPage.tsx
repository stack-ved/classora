import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card, Input } from '../../components/ui';
import { ErrorBanner, InfoBanner } from '../../components/common/StateBanner';
import type {
  AssignmentPDFExtractionResponse,
  AssignmentStatus,
  ClassifiedContentBlock,
  ClassroomResponse,
  QuestionConfidenceTier,
} from '../../types/api';

interface EditableQuestion {
  uid: string;
  label: string;
  prompt: string;
  marks: string;
  sourcePageNumber: number | null;
  continuationPages: number[];
  sectionHeading: string | null;
  extractionSource: 'pdf_text' | 'ocr' | 'manual';
  confidenceTier: QuestionConfidenceTier;
  confidenceScore: number | null;
  classificationReason: string;
  isUncertain: boolean;
  teacherVerified: boolean;
  warnings: string[];
}

function makeUid(): string {
  return `q_${Math.random().toString(36).slice(2, 10)}`;
}

function defaultManualQuestions(): EditableQuestion[] {
  return [
    {
      uid: makeUid(),
      label: 'Q1',
      prompt: 'Solve 2x + 4 = 10',
      marks: '4',
      sourcePageNumber: null,
      continuationPages: [],
      sectionHeading: null,
      extractionSource: 'manual',
      confidenceTier: 'high',
      confidenceScore: null,
      classificationReason: 'Entered manually by teacher.',
      isUncertain: false,
      teacherVerified: true,
      warnings: [],
    },
  ];
}

function formatBlockLabel(cls: string): string {
  return cls
    .toLowerCase()
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export default function CreateAssignmentPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [mode, setMode] = useState<'pdf' | 'manual'>('pdf');
  const [classrooms, setClassrooms] = useState<ClassroomResponse[]>([]);
  const [classroomId, setClassroomId] = useState<string>(
    searchParams.get('classroomId') || ''
  );
  const [subject, setSubject] = useState('Mathematics');
  const [topic, setTopic] = useState('');
  const [academicYear, setAcademicYear] = useState('2026-2027');
  const [assessmentInstructions, setAssessmentInstructions] = useState('');
  const [rubricVersionId, setRubricVersionId] = useState('');
  const [publishedAtLocal, setPublishedAtLocal] = useState('');
  const [allowLateSubmissions, setAllowLateSubmissions] = useState(false);
  const [allowResubmission, setAllowResubmission] = useState(false);

  useEffect(() => {
    if (!actor) return;
    apiClient
      .listTeacherClassrooms(actor)
      .then((res) => {
        setClassrooms(res.items);
        if (!classroomId && res.items.length > 0 && res.items[0]) {
          setClassroomId(res.items[0].classroom_id);
          setSubject(res.items[0].subject || 'Mathematics');
        }
      })
      .catch(() => {
        // Non-fatal if teacher has no classrooms yet
      });
  }, [actor]);

  // PDF upload & extraction state
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [extraction, setExtraction] = useState<AssignmentPDFExtractionResponse | null>(null);
  const [showFilteredContext, setShowFilteredContext] = useState(true);
  const [promotedBlockIds, setPromotedBlockIds] = useState<Set<string>>(new Set());
  const [teacherConfirmed, setTeacherConfirmed] = useState(false);

  // Editable question list
  const [questions, setQuestions] = useState<EditableQuestion[]>(defaultManualQuestions);

  // Assignment configuration
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState(
    'Show all algebraic steps clearly and upload a readable PDF or photo.'
  );
  const [dueAtLocal, setDueAtLocal] = useState('');
  const [status, setStatus] = useState<AssignmentStatus>('open');

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const totalMarks = useMemo(() => {
    return questions.reduce((sum, q) => {
      const val = Number(q.marks);
      return Number.isFinite(val) && val > 0 ? sum + val : sum;
    }, 0);
  }, [questions]);

  const nonQuestionBlocks = useMemo<ClassifiedContentBlock[]>(() => {
    if (!extraction?.classified_blocks) return [];
    return extraction.classified_blocks.filter(
      (b) => b.classification !== 'QUESTION' && b.classification !== 'SUBQUESTION'
    );
  }, [extraction]);

  const unverifiedUncertainCount = useMemo(() => {
    return questions.filter(
      (q) => (q.isUncertain || q.confidenceTier !== 'high') && !q.teacherVerified
    ).length;
  }, [questions]);

  const handleExtractPdf = async () => {
    if (!actor || !selectedFile) return;
    setExtracting(true);
    setError(null);
    setTeacherConfirmed(false);
    setPromotedBlockIds(new Set());
    try {
      const res = await apiClient.extractAssignmentQuestionsFromPdf(actor, selectedFile);
      setExtraction(res);
      if (!title.trim()) {
        const stem = res.filename
          .replace(/\.(pdf|png|jpe?g|webp|bmp|tiff?|gif)$/i, '')
          .replace(/[_-]+/g, ' ')
          .trim();
        setTitle(stem || 'Mathematics Assignment');
      }
      // Pre-fill instructions from extracted document context when available
      const ctxInstr = [
        ...(res.document_context?.exam_rules ?? []),
        ...(res.document_context?.instructions ?? []),
      ];
      if (ctxInstr.length > 0) {
        setDescription(ctxInstr.slice(0, 4).join(' '));
      }

      if (res.questions.length > 0) {
        setQuestions(
          res.questions.map((q, idx) => {
            const tier: QuestionConfidenceTier = q.confidence_tier ?? (q.is_uncertain ? 'medium' : 'high');
            return {
              uid: makeUid(),
              label: q.detected_label || `Q${idx + 1}`,
              prompt: q.prompt,
              marks: q.suggested_marks != null ? String(q.suggested_marks) : '4',
              sourcePageNumber: q.source_page_number,
              continuationPages: q.continuation_pages ?? [],
              sectionHeading: q.section_heading ?? null,
              extractionSource: q.extraction_source,
              confidenceTier: tier,
              confidenceScore: q.confidence_score ?? null,
              classificationReason: q.classification_reason ?? '',
              isUncertain: q.is_uncertain || Boolean(q.requires_teacher_review),
              teacherVerified: !q.is_uncertain && tier === 'high',
              warnings: q.warnings,
            };
          })
        );
      } else {
        setQuestions([]);
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : 'Failed to extract questions from the uploaded PDF.'
      );
    } finally {
      setExtracting(false);
    }
  };

  const handleAddQuestion = () => {
    setQuestions((prev) => [
      ...prev,
      {
        uid: makeUid(),
        label: `Q${prev.length + 1}`,
        prompt: '',
        marks: '4',
        sourcePageNumber: null,
        continuationPages: [],
        sectionHeading: null,
        extractionSource: 'manual',
        confidenceTier: 'high',
        confidenceScore: null,
        classificationReason: 'Added manually by teacher.',
        isUncertain: false,
        teacherVerified: true,
        warnings: [],
      },
    ]);
  };

  const handlePromoteBlockToQuestion = (blk: ClassifiedContentBlock) => {
    setPromotedBlockIds((prev) => new Set(prev).add(blk.block_id));
    setQuestions((prev) => [
      ...prev,
      {
        uid: makeUid(),
        label: `Q${prev.length + 1}`,
        prompt: blk.original_text,
        marks: blk.associated_marks != null ? String(blk.associated_marks) : '4',
        sourcePageNumber: blk.page_number,
        continuationPages: [],
        sectionHeading: null,
        extractionSource: blk.extraction_source,
        confidenceTier: 'medium',
        confidenceScore: blk.confidence_score,
        classificationReason: `Promoted from ${formatBlockLabel(blk.classification)} by teacher.`,
        isUncertain: false,
        teacherVerified: true,
        warnings: [],
      },
    ]);
  };

  const handleRemoveQuestion = (uid: string) => {
    setQuestions((prev) => prev.filter((q) => q.uid !== uid));
  };

  const handleConfirmQuestion = (uid: string) => {
    setQuestions((prev) =>
      prev.map((q) =>
        q.uid === uid ? { ...q, teacherVerified: true, isUncertain: false } : q
      )
    );
  };

  const handleMergeWithPrevious = (index: number) => {
    if (index <= 0) return;
    setQuestions((prev) => {
      const target = prev[index - 1];
      const current = prev[index];
      if (!target || !current) return prev;
      const mergedMarks = (Number(target.marks) || 0) + (Number(current.marks) || 0);
      const mergedPages = Array.from(
        new Set([
          ...target.continuationPages,
          ...(current.sourcePageNumber && current.sourcePageNumber !== target.sourcePageNumber
            ? [current.sourcePageNumber]
            : []),
          ...current.continuationPages,
        ])
      );
      const updatedTarget: EditableQuestion = {
        ...target,
        prompt: `${target.prompt.trim()}\n${current.prompt.trim()}`,
        marks: String(mergedMarks > 0 ? mergedMarks : 4),
        continuationPages: mergedPages,
        teacherVerified: true,
        isUncertain: false,
      };
      return [...prev.slice(0, index - 1), updatedTarget, ...prev.slice(index + 1)];
    });
  };

  const handleSplitQuestion = (index: number) => {
    setQuestions((prev) => {
      const current = prev[index];
      if (!current) return prev;
      const lines = current.prompt
        .split('\n')
        .map((l) => l.trim())
        .filter(Boolean);
      let firstPart: string;
      let secondPart: string;
      if (lines.length >= 2) {
        const mid = Math.ceil(lines.length / 2);
        firstPart = lines.slice(0, mid).join('\n');
        secondPart = lines.slice(mid).join('\n');
      } else {
        const half = Math.ceil(current.prompt.length / 2);
        firstPart = current.prompt.slice(0, half).trim();
        secondPart = current.prompt.slice(half).trim() || 'Edit split question prompt';
      }
      const origMarks = Number(current.marks) || 4;
      const splitMarks = Math.max(0.5, Number((origMarks / 2).toFixed(1)));
      const q1: EditableQuestion = {
        ...current,
        prompt: firstPart,
        marks: String(splitMarks),
        teacherVerified: true,
        isUncertain: false,
      };
      const q2: EditableQuestion = {
        ...current,
        uid: makeUid(),
        label: `Q${index + 2}`,
        prompt: secondPart,
        marks: String(splitMarks),
        teacherVerified: true,
        isUncertain: false,
        warnings: [],
      };
      return [...prev.slice(0, index), q1, q2, ...prev.slice(index + 1)];
    });
  };

  const handleMoveQuestion = (index: number, delta: -1 | 1) => {
    setQuestions((prev) => {
      const target = index + delta;
      if (target < 0 || target >= prev.length) return prev;
      const copy = [...prev];
      const [moved] = copy.splice(index, 1);
      if (!moved) return prev;
      copy.splice(target, 0, moved);
      return copy;
    });
  };

  const handleUpdateQuestion = (
    uid: string,
    patch: Partial<Pick<EditableQuestion, 'prompt' | 'marks' | 'label'>>
  ) => {
    setQuestions((prev) =>
      prev.map((q) => (q.uid === uid ? { ...q, ...patch } : q))
    );
  };

  const handlePublish = async (e: React.FormEvent, overrideStatus?: AssignmentStatus) => {
    e.preventDefault();
    if (!actor) return;
    setError(null);

    const targetStatus = overrideStatus ?? status;

    if (!classroomId.trim()) {
      setError('Target classroom is mandatory. Select a class or create one first.');
      return;
    }
    if (!title.trim()) {
      setError('Assignment title is required.');
      return;
    }
    if (questions.length === 0) {
      setError('Add or promote at least one genuine question before creating the assignment.');
      return;
    }
    if (extraction && unverifiedUncertainCount > 0) {
      setError(
        `Please confirm or reject all ${unverifiedUncertainCount} uncertain/medium-confidence question(s) before publishing.`
      );
      return;
    }
    if (extraction && !teacherConfirmed) {
      setError(
        'Confirm that you have reviewed all extracted questions before creating the assignment.'
      );
      return;
    }

    const formattedQuestions = [];
    let computedTotal = 0;
    for (let i = 0; i < questions.length; i++) {
      const q = questions[i];
      if (!q) continue;
      const prompt = q.prompt.trim();
      const marksNum = Number(q.marks);
      if (!prompt) {
        setError(`Question ${i + 1} prompt cannot be empty.`);
        return;
      }
      if (!Number.isFinite(marksNum) || marksNum <= 0) {
        setError(`Question ${i + 1} marks must be a positive number.`);
        return;
      }
      computedTotal += marksNum;
      formattedQuestions.push({
        question_id: `q${i + 1}`,
        prompt,
        max_marks: Number(marksNum.toFixed(4)),
      });
    }

    const dueAtIso = dueAtLocal ? new Date(dueAtLocal).toISOString() : null;
    const publishedAtIso = publishedAtLocal ? new Date(publishedAtLocal).toISOString() : null;

    setSubmitting(true);
    try {
      await apiClient.createAssignment(actor, {
        title: title.trim(),
        description: description.trim(),
        subject: subject.trim() || 'Mathematics',
        topic: topic.trim(),
        assessment_instructions: assessmentInstructions.trim(),
        academic_year: academicYear.trim() || '2026-2027',
        rubric_version_id: rubricVersionId.trim() || null,
        questions: formattedQuestions,
        total_max_marks: Number(computedTotal.toFixed(4)),
        classroom_id: classroomId,
        published_at: targetStatus === 'open' ? publishedAtIso : null,
        due_at: dueAtIso,
        due_timezone: 'Asia/Kathmandu',
        allow_late_submissions: allowLateSubmissions,
        allow_resubmission: allowResubmission,
        status: targetStatus,
        source_document_ref: extraction ? extraction.source_document_ref : null,
        teacher_confirmed_extraction: extraction ? teacherConfirmed : false,
      });
      navigate(`/teacher/classrooms/${classroomId}`);
    } catch (err) {
      if (err instanceof ApiError) {
        const fieldText =
          err.fieldErrors.length > 0
            ? ' — ' + err.fieldErrors.map((fe) => `${fe.field}: ${fe.message}`).join('; ')
            : '';
        setError(`${err.detail}${fieldText}`);
      } else {
        setError('Failed to create assignment.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div style={{ maxWidth: 'var(--container-narrow)', margin: '0 auto' }}>
      <div className="nm-page-header">
        <div>
          <h1>Create Assignment</h1>
          <p>
            Upload a question paper PDF to intelligently extract only genuine mathematical
            questions (filtering out instructions, headings, rules, and examples), or enter
            questions manually. Nothing is published until you confirm.
          </p>
        </div>
        <div className="nm-actions">
          <Button
            type="button"
            variant={mode === 'pdf' ? 'primary' : 'secondary'}
            size="sm"
            onClick={() => setMode('pdf')}
          >
            Upload PDF
          </Button>
          <Button
            type="button"
            variant={mode === 'manual' ? 'primary' : 'secondary'}
            size="sm"
            onClick={() => {
              setMode('manual');
              setExtraction(null);
              setTeacherConfirmed(false);
              if (questions.length === 0) {
                setQuestions(defaultManualQuestions());
              }
            }}
          >
            Manual Entry
          </Button>
        </div>
      </div>

      {error && <ErrorBanner message={error} />}

      {mode === 'pdf' && (
        <Card
          title="Step 1: Upload Assignment Question Paper (PDF or Image)"
          subtitle="Supports single-page or multi-page PDFs and clear question-paper photos (JPG, JPEG, PNG, WEBP, BMP, TIFF, GIF)."
        >
          <div className="nm-input-group">
            <label className="nm-input__label" htmlFor="assignment-pdf-file">
              Question Paper (PDF or Image)
            </label>
            <input
              id="assignment-pdf-file"
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff,.gif,application/pdf,image/*"
              className="nm-input__field"
              onChange={(e) => {
                setSelectedFile(e.target.files?.[0] ?? null);
                setError(null);
              }}
            />
            {selectedFile && (
              <p className="nm-input__helper">
                Selected: <strong>{selectedFile.name}</strong> (
                {(selectedFile.size / 1024).toFixed(1)} KB)
              </p>
            )}
          </div>

          <div className="nm-actions">
            <Button
              type="button"
              variant="primary"
              disabled={!selectedFile || extracting}
              onClick={() => void handleExtractPdf()}
            >
              {extracting ? 'Analyzing Question Paper...' : 'Extract Questions from Document'}
            </Button>
            {extraction && (
              <>
                <Badge variant="success">
                  Original file preserved ({extraction.page_count} page
                  {extraction.page_count === 1 ? '' : 's'})
                </Badge>
                <Badge variant="neutral">
                  {extraction.classifier_used === 'gemini_semantic'
                    ? 'Gemini Semantic Understanding'
                    : 'Conservative Rule Classifier'}
                </Badge>
                {extraction.document_context && (
                  <Badge variant="default">
                    Filtered {extraction.document_context.filtered_non_question_count} non-question
                    block(s)
                  </Badge>
                )}
              </>
            )}
          </div>

          {extraction && extraction.warnings.length > 0 && (
            <div style={{ marginTop: 'var(--space-4)' }}>
              <InfoBanner
                tone="warning"
                title="Extraction Notices — Teacher Review Required"
                message={extraction.warnings.join(' ')}
              />
            </div>
          )}
        </Card>
      )}

      {extraction && nonQuestionBlocks.length > 0 && (
        <div style={{ marginTop: 'var(--space-6)' }}>
          <Card
            title={`Preserved Document Context (${nonQuestionBlocks.length} Non-Question Block${nonQuestionBlocks.length === 1 ? '' : 's'})`}
            subtitle="Instructions, examination rules, headings, examples, and metadata were excluded from automatic questions. Promote any block below if it should be a question."
          >
            <div style={{ marginBottom: 'var(--space-3)' }}>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setShowFilteredContext((prev) => !prev)}
              >
                {showFilteredContext ? 'Hide Filtered Context' : 'Show Filtered Context'}
              </Button>
            </div>

            {showFilteredContext && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
                {nonQuestionBlocks.map((blk) => {
                  const alreadyPromoted = promotedBlockIds.has(blk.block_id);
                  return (
                    <div
                      key={blk.block_id}
                      style={{
                        border: '1px solid var(--color-border)',
                        borderRadius: 'var(--radius-sm)',
                        padding: 'var(--space-3)',
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'flex-start',
                        gap: 'var(--space-3)',
                        backgroundColor: 'var(--color-surface)',
                      }}
                    >
                      <div style={{ flex: 1 }}>
                        <div className="nm-actions" style={{ marginBottom: 'var(--space-1)' }}>
                          <Badge variant="neutral" size="sm">
                            {formatBlockLabel(blk.classification)}
                          </Badge>
                          <Badge variant="neutral" size="sm">
                            Page {blk.page_number}
                          </Badge>
                        </div>
                        <div style={{ fontSize: 'var(--text-sm)', whiteSpace: 'pre-wrap' }}>
                          {blk.original_text}
                        </div>
                        <div
                          style={{
                            fontSize: 'var(--text-xs)',
                            color: 'var(--color-text-muted)',
                            marginTop: '2px',
                          }}
                        >
                          {blk.reason}
                        </div>
                      </div>
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={alreadyPromoted}
                        onClick={() => handlePromoteBlockToQuestion(blk)}
                      >
                        {alreadyPromoted ? 'Promoted' : 'Promote to Question'}
                      </Button>
                    </div>
                  );
                })}
              </div>
            )}
          </Card>
        </div>
      )}

      <form onSubmit={(e) => void handlePublish(e)} style={{ marginTop: 'var(--space-6)' }}>
        <Card
          title={
            extraction
              ? 'Step 2: Review, Verify & Edit Detected Questions'
              : 'Questions & Mark Allocation'
          }
          subtitle={`Total Marks: ${Number(totalMarks.toFixed(2))} across ${questions.length} question(s)`}
        >
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
            {questions.length === 0 && (
              <InfoBanner
                tone="info"
                title="No Genuine Questions Detected"
                message="Zero actual questions were extracted (non-question rules/instructions were filtered out). Promote any block above or click '+ Add Question' below."
              />
            )}

            {questions.map((q, index) => (
              <div
                key={q.uid}
                style={{
                  border:
                    q.isUncertain && !q.teacherVerified
                      ? '1px solid var(--color-warning)'
                      : '1px solid var(--color-border)',
                  borderRadius: 'var(--radius-md)',
                  padding: 'var(--space-4)',
                  backgroundColor: 'var(--color-surface-hover)',
                }}
              >
                <div
                  className="nm-actions"
                  style={{ justifyContent: 'space-between', marginBottom: 'var(--space-3)' }}
                >
                  <div className="nm-actions">
                    <strong>Question {index + 1}</strong>
                    {q.sectionHeading && (
                      <Badge variant="neutral" size="sm">
                        {q.sectionHeading}
                      </Badge>
                    )}
                    {q.sourcePageNumber != null && (
                      <Badge variant="neutral" size="sm">
                        Page {q.sourcePageNumber}
                        {q.continuationPages.length > 0
                          ? `–${Math.max(...q.continuationPages)}`
                          : ''}
                      </Badge>
                    )}
                    {q.teacherVerified ? (
                      <Badge variant="success" size="sm">
                        {q.confidenceTier === 'high' ? 'High Confidence' : 'Confirmed by Teacher'}
                      </Badge>
                    ) : q.confidenceTier === 'low' ? (
                      <Badge variant="error" size="sm">
                        Low Confidence — Review Required
                      </Badge>
                    ) : (
                      <Badge variant="warning" size="sm">
                        Medium Confidence — Verify
                      </Badge>
                    )}
                  </div>
                  <div className="nm-actions">
                    {!q.teacherVerified && (
                      <Button
                        type="button"
                        variant="primary"
                        size="sm"
                        onClick={() => handleConfirmQuestion(q.uid)}
                      >
                        Confirm
                      </Button>
                    )}
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={index === 0}
                      onClick={() => handleMergeWithPrevious(index)}
                    >
                      Merge Up
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      onClick={() => handleSplitQuestion(index)}
                    >
                      Split
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={index === 0}
                      onClick={() => handleMoveQuestion(index, -1)}
                    >
                      Up
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={index === questions.length - 1}
                      onClick={() => handleMoveQuestion(index, 1)}
                    >
                      Down
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => handleRemoveQuestion(q.uid)}
                    >
                      Reject
                    </Button>
                  </div>
                </div>

                {q.classificationReason && (
                  <p
                    style={{
                      fontSize: 'var(--text-xs)',
                      color: 'var(--color-text-muted)',
                      marginBottom: 'var(--space-2)',
                    }}
                  >
                    {q.classificationReason}
                    {q.confidenceScore != null ? ` (score: ${Math.round(q.confidenceScore * 100)}%)` : ''}
                  </p>
                )}

                {q.warnings.length > 0 && (
                  <p
                    style={{
                      fontSize: 'var(--text-xs)',
                      color: 'var(--color-warning)',
                      marginBottom: 'var(--space-2)',
                    }}
                  >
                    {q.warnings.join(' ')}
                  </p>
                )}

                <div className="nm-input-group">
                  <label className="nm-input__label" htmlFor={`prompt-${q.uid}`}>
                    Question Text
                  </label>
                  <textarea
                    id={`prompt-${q.uid}`}
                    className="nm-textarea"
                    rows={3}
                    value={q.prompt}
                    onChange={(e) => handleUpdateQuestion(q.uid, { prompt: e.target.value })}
                    required
                  />
                </div>

                <div className="nm-grid nm-grid--2">
                  <Input
                    id={`label-${q.uid}`}
                    label="Question Number / Label"
                    value={q.label}
                    onChange={(e) => handleUpdateQuestion(q.uid, { label: e.target.value })}
                  />
                  <Input
                    id={`marks-${q.uid}`}
                    label="Marks"
                    type="number"
                    step="0.5"
                    min="0.5"
                    value={q.marks}
                    onChange={(e) => handleUpdateQuestion(q.uid, { marks: e.target.value })}
                    required
                  />
                </div>
              </div>
            ))}

            <div className="nm-actions" style={{ justifyContent: 'space-between' }}>
              <Button type="button" variant="outline" size="sm" onClick={handleAddQuestion}>
                + Add Question
              </Button>
              <strong style={{ fontSize: 'var(--text-sm)' }}>
                Dynamic Total Marks: {Number(totalMarks.toFixed(2))}
              </strong>
            </div>

            {extraction && (
              <label
                style={{
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: 'var(--space-2)',
                  fontSize: 'var(--text-sm)',
                  padding: 'var(--space-3)',
                  borderRadius: 'var(--radius-md)',
                  backgroundColor: 'var(--color-warning-bg)',
                  color: 'var(--color-warning-text)',
                }}
              >
                <input
                  type="checkbox"
                  checked={teacherConfirmed}
                  onChange={(e) => setTeacherConfirmed(e.target.checked)}
                  style={{ marginTop: '3px' }}
                />
                <span>
                  I have reviewed and confirmed all extracted questions, mathematical notation,
                  and mark allocations
                  {unverifiedUncertainCount > 0
                    ? ` (${unverifiedUncertainCount} uncertain item(s) still require individual confirmation)`
                    : '.'}
                </span>
              </label>
            )}
          </div>
        </Card>

        <div style={{ marginTop: 'var(--space-6)' }}>
          <Card title="Step 3: Assignment Details & Publication">
            <Input
              id="assign-title"
              label="Assignment Title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Grade 9 Linear Equations Worksheet"
              required
            />

            <div className="nm-input-group">
              <label className="nm-input__label" htmlFor="assign-desc">
                Instructions for Students
              </label>
              <textarea
                id="assign-desc"
                className="nm-textarea"
                rows={2}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>

            <div className="nm-input-group">
              <label className="nm-input__label" htmlFor="assign-classroom">
                Target Classroom (Required — only students enrolled in this class can access)
              </label>
              {classrooms.length === 0 ? (
                <div className="nm-banner nm-banner--warning">
                  No classrooms found.{' '}
                  <button
                    type="button"
                    className="nm-btn nm-btn--secondary nm-btn--sm"
                    style={{ marginLeft: '8px' }}
                    onClick={() => navigate('/teacher/classrooms')}
                  >
                    Create Classroom First
                  </button>
                </div>
              ) : (
                <select
                  id="assign-classroom"
                  className="nm-select"
                  value={classroomId}
                  required
                  onChange={(e) => {
                    setClassroomId(e.target.value);
                    const found = classrooms.find((c) => c.classroom_id === e.target.value);
                    if (found?.subject) setSubject(found.subject);
                  }}
                >
                  <option value="">-- Select a Classroom --</option>
                  {classrooms.map((c) => (
                    <option key={c.classroom_id} value={c.classroom_id}>
                      {c.name} ({c.subject} • {c.grade_level})
                    </option>
                  ))}
                </select>
              )}
            </div>

            <div className="nm-grid nm-grid--3">
              <Input
                id="assign-subject"
                label="Subject"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                placeholder="Mathematics"
                required
              />
              <Input
                id="assign-topic"
                label="Topic / Chapter"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder="e.g. Linear Equations"
              />
              <Input
                id="assign-year"
                label="Academic Year"
                value={academicYear}
                onChange={(e) => setAcademicYear(e.target.value)}
                placeholder="2026-2027"
                required
              />
            </div>

            <div className="nm-grid nm-grid--2">
              <Input
                id="assign-rubric-id"
                label="Grading Rubric Reference (Optional)"
                value={rubricVersionId}
                onChange={(e) => setRubricVersionId(e.target.value)}
                placeholder="e.g. rubric_algebra_v1"
              />
              <Input
                id="assign-pub-at"
                label="Scheduled Publication Date (Optional)"
                type="datetime-local"
                value={publishedAtLocal}
                onChange={(e) => setPublishedAtLocal(e.target.value)}
              />
            </div>

            <div className="nm-input-group">
              <label className="nm-input__label" htmlFor="assign-eval-instr">
                Assessment & Grading Instructions (Optional)
              </label>
              <textarea
                id="assign-eval-instr"
                className="nm-textarea"
                rows={2}
                value={assessmentInstructions}
                onChange={(e) => setAssessmentInstructions(e.target.value)}
                placeholder="e.g. Award partial credit for valid algebraic setup and error-carried-forward."
              />
            </div>

            <div className="nm-grid nm-grid--2">
              <Input
                id="assign-due-at"
                label="Submission Deadline (Asia/Kathmandu)"
                type="datetime-local"
                value={dueAtLocal}
                onChange={(e) => setDueAtLocal(e.target.value)}
              />

              <div className="nm-input-group">
                <label className="nm-input__label" htmlFor="assign-status">
                  Publication Status
                </label>
                <select
                  id="assign-status"
                  className="nm-select"
                  value={status}
                  onChange={(e) => setStatus(e.target.value as AssignmentStatus)}
                >
                  <option value="open">Publish Now (Notify Enrolled Students)</option>
                  <option value="draft">Draft (Save Without Publishing)</option>
                </select>
              </div>
            </div>

            <div style={{ display: 'grid', gap: 'var(--space-2)', marginBottom: 'var(--space-4)' }}>
              <label
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 'var(--space-2)',
                  fontSize: 'var(--text-sm)',
                }}
              >
                <input
                  type="checkbox"
                  checked={allowLateSubmissions}
                  onChange={(e) => setAllowLateSubmissions(e.target.checked)}
                />
                Allow late submissions after deadline (marked as Late automatically)
              </label>
              <label
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 'var(--space-2)',
                  fontSize: 'var(--text-sm)',
                }}
              >
                <input
                  type="checkbox"
                  checked={allowResubmission}
                  onChange={(e) => setAllowResubmission(e.target.checked)}
                />
                Allow student resubmission before release (preserves previous versions)
              </label>
            </div>

            {error && (
              <div style={{ marginBottom: 'var(--space-4)' }}>
                <ErrorBanner message={error} />
              </div>
            )}

            <div className="nm-actions" style={{ marginTop: 'var(--space-4)' }}>
              <Button
                type="submit"
                variant="primary"
                disabled={
                  submitting ||
                  !classroomId ||
                  questions.length === 0 ||
                  (extraction !== null && (!teacherConfirmed || unverifiedUncertainCount > 0))
                }
              >
                {submitting
                  ? 'Saving Assignment...'
                  : status === 'open'
                    ? 'Confirm & Publish Assignment'
                    : 'Save Draft Assignment'}
              </Button>
              {status === 'open' && (
                <Button
                  type="button"
                  variant="secondary"
                  disabled={submitting || !classroomId || questions.length === 0}
                  onClick={(e) => handlePublish(e, 'draft')}
                >
                  Save as Draft
                </Button>
              )}
              <Button
                type="button"
                variant="secondary"
                onClick={() => navigate('/teacher/assignments')}
              >
                Cancel
              </Button>
            </div>
          </Card>
        </div>
      </form>
    </div>
  );
}
