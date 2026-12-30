import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card } from '../../components/ui';
import { ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';
import type { AssignmentResponse, SubmissionUploadResponse } from '../../types/api';

const ACCEPTED_EXTENSIONS = new Set([
  '.pdf',
  '.png',
  '.jpg',
  '.jpeg',
  '.webp',
  '.bmp',
  '.tif',
  '.tiff',
  '.gif',
  '.heic',
  '.heif',
]);

const MAX_UPLOAD_BYTES = 10 * 1024 * 1024; // 10 MB

interface SelectedUploadItem {
  id: string;
  file: File;
  isPdf: boolean;
  previewUrl: string | null;
}

function getExt(filename: string): string {
  const idx = filename.lastIndexOf('.');
  return idx >= 0 ? filename.slice(idx).toLowerCase() : '';
}

function isPdfFile(file: File): boolean {
  return file.type === 'application/pdf' || getExt(file.name) === '.pdf';
}

export default function StudentSubmitPage(): React.ReactElement {
  const { assignmentId } = useParams<{ assignmentId: string }>();
  const { actor } = useDemoAuth();
  const navigate = useNavigate();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [assignment, setAssignment] = useState<AssignmentResponse | null>(null);
  const [identityComplete, setIdentityComplete] = useState<boolean>(true);
  const [missingFields, setMissingFields] = useState<string[]>([]);
  const [selectedItems, setSelectedItems] = useState<SelectedUploadItem[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SubmissionUploadResponse | null>(null);

  useEffect(() => {
    if (!actor || !assignmentId) return;
    setLoading(true);
    Promise.all([
      apiClient.getAssignment(actor, assignmentId),
      apiClient.getMyStudentProfile(actor).catch(() => null),
    ])
      .then(([res, prof]) => {
        setAssignment(res);
        if (prof) {
          setIdentityComplete(Boolean(prof.is_identity_complete));
          setMissingFields(prof.missing_identity_fields ?? []);
        }
      })
      .catch((err) =>
        setError(err instanceof ApiError ? err.detail : 'Failed to load assignment.')
      )
      .finally(() => setLoading(false));
  }, [actor, assignmentId]);

  useEffect(() => {
    return () => {
      for (const item of selectedItems) {
        if (item.previewUrl) URL.revokeObjectURL(item.previewUrl);
      }
    };
  }, [selectedItems]);

  const addFiles = (incoming: FileList | File[]) => {
    setError(null);
    const list = Array.from(incoming);
    if (list.length === 0) return;

    const validated: SelectedUploadItem[] = [];
    for (const file of list) {
      const ext = getExt(file.name);
      if (!ACCEPTED_EXTENSIONS.has(ext)) {
        setError(
          `Unsupported file "${file.name}". Please upload a PDF or clear photo (JPG, JPEG, PNG, WEBP, BMP, TIFF, GIF).`
        );
        return;
      }
      if (file.size <= 0) {
        setError(`"${file.name}" is empty.`);
        return;
      }
      const pdf = isPdfFile(file);
      validated.push({
        id: `${file.name}-${file.size}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        file,
        isPdf: pdf,
        previewUrl: pdf ? null : URL.createObjectURL(file),
      });
    }

    const incomingHasPdf = validated.some((i) => i.isPdf);
    const existingHasPdf = selectedItems.some((i) => i.isPdf);

    const first = validated[0];
    // If selecting a PDF, replace any existing selection (single PDF per submission)
    if (incomingHasPdf && first) {
      if (validated.length > 1) {
        for (const v of validated) {
          if (v.previewUrl) URL.revokeObjectURL(v.previewUrl);
        }
        setError('Upload either a single PDF file or one or more answer-sheet images (not mixed).');
        return;
      }
      if (first.file.size > MAX_UPLOAD_BYTES) {
        setError('File exceeds the 10 MB maximum upload size.');
        return;
      }
      for (const old of selectedItems) {
        if (old.previewUrl) URL.revokeObjectURL(old.previewUrl);
      }
      setSelectedItems(validated);
      return;
    }

    // Adding image(s): if existing was a PDF, replace it with the images; otherwise append
    const base = existingHasPdf ? [] : selectedItems;
    if (existingHasPdf) {
      for (const old of selectedItems) {
        if (old.previewUrl) URL.revokeObjectURL(old.previewUrl);
      }
    }
    const combined = [...base, ...validated];
    const totalBytes = combined.reduce((acc, item) => acc + item.file.size, 0);
    if (totalBytes > MAX_UPLOAD_BYTES) {
      for (const v of validated) {
        if (v.previewUrl) URL.revokeObjectURL(v.previewUrl);
      }
      setError('Combined upload size exceeds the 10 MB maximum limit.');
      return;
    }
    setSelectedItems(combined);
  };

  const removeItem = (id: string) => {
    setSelectedItems((prev) => {
      const target = prev.find((i) => i.id === id);
      if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl);
      return prev.filter((i) => i.id !== id);
    });
  };

  const moveItem = (index: number, direction: -1 | 1) => {
    setSelectedItems((prev) => {
      const nextIdx = index + direction;
      if (nextIdx < 0 || nextIdx >= prev.length) return prev;
      const copy = [...prev];
      const [moved] = copy.splice(index, 1);
      if (!moved) return prev;
      copy.splice(nextIdx, 0, moved);
      return copy;
    });
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor || !assignmentId || selectedItems.length === 0) return;
    setUploading(true);
    setError(null);
    try {
      const files = selectedItems.map((i) => i.file);
      const payload: File | File[] = files.length === 1 && files[0] ? files[0] : files;
      const res = await apiClient.submitAssignmentDocument(actor, assignmentId, payload);
      setResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to upload submission.');
    } finally {
      setUploading(false);
    }
  };

  if (loading) return <LoadingState message="Loading assignment details..." />;

  const totalSizeKb = selectedItems.reduce((acc, i) => acc + i.file.size, 0) / 1024;

  return (
    <div style={{ maxWidth: 'var(--container-narrow)', margin: '0 auto' }}>
      <div className="nm-page-header">
        <div>
          <h1>Submit Assignment</h1>
          <p>{assignment ? assignment.title : assignmentId}</p>
        </div>
        <Link to="/student/assignments">
          <Button variant="secondary" size="sm">Back</Button>
        </Link>
      </div>

      {error && <ErrorBanner message={error} />}

      {!identityComplete && (
        <div style={{ marginBottom: 'var(--space-4)' }}>
          <InfoBanner
            title="Student Identity Required Before Submission"
            message={`Please complete your student profile (${missingFields.join(', ')}) before submitting work.`}
          />
          <div style={{ marginTop: 'var(--space-2)' }}>
            <Link to="/student/portfolio">
              <Button variant="primary" size="sm">
                Complete My Student Identity
              </Button>
            </Link>
          </div>
        </div>
      )}

      {assignment && (
        <div style={{ marginBottom: 'var(--space-4)' }}>
          <Card
            title="Assignment Questions & Deadline"
            subtitle={`Maximum Marks: ${assignment.total_max_marks} • ${
              assignment.due_at
                ? `Due: ${new Date(assignment.due_at).toLocaleString()} (${assignment.due_timezone})`
                : 'No deadline'
            }`}
            footer={
              <div className="nm-actions" style={{ justifyContent: 'space-between' }}>
                <Badge variant={assignment.allow_late_submissions ? 'warning' : 'neutral'} size="sm">
                  {assignment.allow_late_submissions
                    ? 'Late submissions allowed (marked late)'
                    : 'Strict deadline (no late submissions)'}
                </Badge>
                {assignment.has_source_document && actor && assignmentId && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={async () => {
                      try {
                        const blob = await apiClient.fetchAssignmentSourcePdfBlob(
                          actor,
                          assignmentId
                        );
                        const url = URL.createObjectURL(blob);
                        window.open(url, '_blank', 'noopener,noreferrer');
                      } catch (err) {
                        setError(
                          err instanceof ApiError ? err.detail : 'Could not open assignment file.'
                        );
                      }
                    }}
                  >
                    Open Original Assignment File
                  </Button>
                )}
              </div>
            }
          >
            {assignment.description && (
              <p style={{ fontSize: 'var(--text-sm)', marginBottom: 'var(--space-3)' }}>
                {assignment.description}
              </p>
            )}
            <ol style={{ paddingLeft: 'var(--space-5)', fontSize: 'var(--text-sm)' }}>
              {assignment.questions.map((q) => (
                <li key={q.question_id} style={{ marginBottom: 'var(--space-2)' }}>
                  {q.prompt} <strong>({q.max_marks} marks)</strong>
                </li>
              ))}
            </ol>
          </Card>
        </div>
      )}

      {result ? (
        <Card title="Submission Received">
          <InfoBanner
            tone="success"
            title={result.submission.is_late ? 'Uploaded Successfully (Late Submission)' : 'Uploaded Successfully (On Time)'}
            message={`Submission ${result.submission.submission_id} (${result.submission.document_metadata.page_count} page${result.submission.document_metadata.page_count === 1 ? '' : 's'}) has been recorded and sent to your teacher's review queue. Marks and feedback will appear once your teacher reviews and releases them.`}
          />
          {result.warnings.length > 0 && (
            <InfoBanner
              tone="warning"
              title="Processing Notes"
              message={result.warnings.join(' ')}
            />
          )}
          <div className="nm-actions">
            <Button variant="primary" onClick={() => navigate('/student/submissions')}>
              View My Submissions
            </Button>
          </div>
        </Card>
      ) : (
        <Card
          title="Upload Solution Document"
          subtitle="Upload your answer sheet as a PDF or clear photo (JPG, JPEG, PNG, WEBP and other supported image formats)."
        >
          <form onSubmit={(e) => void handleUpload(e)}>
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                if (e.dataTransfer.files?.length) {
                  addFiles(e.dataTransfer.files);
                }
              }}
              style={{
                border: dragActive
                  ? '2px dashed var(--color-primary)'
                  : '1.5px dashed var(--color-border)',
                borderRadius: '14px',
                padding: '1.5rem',
                textAlign: 'center',
                background: dragActive ? 'rgba(59, 130, 246, 0.08)' : 'rgba(15, 23, 42, 0.28)',
                marginBottom: 'var(--space-4)',
                transition: 'all 0.2s ease',
              }}
            >
              <p style={{ margin: '0 0 0.5rem', fontWeight: 600 }}>
                Drag &amp; drop your answer sheet here, or browse files
              </p>
              <p className="nm-muted" style={{ margin: '0 0 0.9rem', fontSize: '0.84rem' }}>
                Supports PDF, JPG, JPEG, PNG, WEBP, BMP, TIFF, and GIF (up to 10 MB total). You can select multiple photos in page order.
              </p>
              <input
                ref={fileInputRef}
                id="submission-file"
                type="file"
                multiple
                accept=".pdf,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff,.gif,.heic,.heif,application/pdf,image/*"
                className="nm-input__field"
                onChange={(e) => {
                  if (e.target.files?.length) {
                    addFiles(e.target.files);
                  }
                  e.target.value = '';
                }}
              />
            </div>

            {selectedItems.length > 0 && (
              <div style={{ marginBottom: 'var(--space-4)', display: 'grid', gap: '0.75rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
                  <span style={{ fontSize: '0.88rem', fontWeight: 600 }}>
                    Selected {selectedItems.length} file{selectedItems.length === 1 ? '' : 's'} ({totalSizeKb.toFixed(1)} KB total)
                  </span>
                  {selectedItems.length > 1 && (
                    <span className="nm-muted" style={{ fontSize: '0.8rem' }}>
                      Pages will be submitted in the exact order shown below.
                    </span>
                  )}
                </div>

                <div style={{ display: 'grid', gap: '0.65rem' }}>
                  {selectedItems.map((item, idx) => (
                    <div
                      key={item.id}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '0.85rem',
                        padding: '0.65rem',
                        borderRadius: '12px',
                        border: '1px solid var(--color-border)',
                        background: 'rgba(15, 23, 42, 0.35)',
                      }}
                    >
                      {item.previewUrl ? (
                        <img
                          src={item.previewUrl}
                          alt={`Page ${idx + 1} preview`}
                          style={{
                            width: '72px',
                            height: '72px',
                            objectFit: 'cover',
                            borderRadius: '8px',
                            border: '1px solid var(--color-border)',
                            flexShrink: 0,
                          }}
                        />
                      ) : (
                        <div
                          style={{
                            width: '72px',
                            height: '72px',
                            borderRadius: '8px',
                            border: '1px solid var(--color-border)',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            fontWeight: 700,
                            fontSize: '0.85rem',
                            flexShrink: 0,
                          }}
                        >
                          PDF
                        </div>
                      )}

                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ fontWeight: 600, fontSize: '0.9rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {selectedItems.length > 1 ? `Page ${idx + 1}: ` : ''}
                          {item.file.name}
                        </div>
                        <div className="nm-muted" style={{ fontSize: '0.8rem' }}>
                          {(item.file.size / 1024).toFixed(1)} KB &bull;{' '}
                          {item.isPdf ? 'PDF Document' : 'Answer Sheet Image'}
                        </div>
                      </div>

                      <div className="nm-actions" style={{ flexShrink: 0 }}>
                        {selectedItems.length > 1 && (
                          <>
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              disabled={idx === 0}
                              onClick={() => moveItem(idx, -1)}
                            >
                              ↑
                            </Button>
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              disabled={idx === selectedItems.length - 1}
                              onClick={() => moveItem(idx, 1)}
                            >
                              ↓
                            </Button>
                          </>
                        )}
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          onClick={() => removeItem(item.id)}
                        >
                          Remove
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="nm-actions">
              <Button
                type="submit"
                variant="primary"
                disabled={uploading || selectedItems.length === 0}
              >
                {uploading
                  ? 'Uploading & Processing...'
                  : selectedItems.length > 1
                    ? `Submit ${selectedItems.length} Answer Sheet Images`
                    : 'Submit Assignment'}
              </Button>
            </div>
          </form>
        </Card>
      )}
    </div>
  );
}
