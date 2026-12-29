import React, { useEffect, useState } from 'react';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card, Input } from '../../components/ui';
import { ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';
import type {
  ClassroomResponse,
  PracticalAssessmentResponse,
  PracticalCriterion,
  PracticalSheetResponse,
} from '../../types/api';

const DEFAULT_CRITERIA: PracticalCriterion[] = [
  { criterion_id: 'prep', name: 'Preparation', max_marks: 5 },
  { criterion_id: 'proc', name: 'Procedure', max_marks: 5 },
  { criterion_id: 'exec', name: 'Practical execution', max_marks: 5 },
  { criterion_id: 'obs', name: 'Observation', max_marks: 5 },
  { criterion_id: 'viva', name: 'Viva and explanation', max_marks: 5 },
];

export default function TeacherPracticalsPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const [classrooms, setClassrooms] = useState<ClassroomResponse[]>([]);
  const [selectedClassId, setSelectedClassId] = useState('');
  const [practicals, setPracticals] = useState<PracticalAssessmentResponse[]>([]);
  const [activeSheet, setActiveSheet] = useState<PracticalSheetResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create form state
  const [title, setTitle] = useState('');
  const [subject, setSubject] = useState('Mathematics');
  const [academicYear, setAcademicYear] = useState('2026-2027');
  const [examDate, setExamDate] = useState(new Date().toISOString().slice(0, 10));
  const [criteria, setCriteria] = useState<PracticalCriterion[]>(DEFAULT_CRITERIA);
  const [creating, setCreating] = useState(false);

  // Per-student editable sheet state
  const [draftMarks, setDraftMarks] = useState<Record<string, Record<string, string>>>({});
  const [draftRemarks, setDraftRemarks] = useState<Record<string, string>>({});
  const [savingStudentId, setSavingStudentId] = useState<string | null>(null);

  useEffect(() => {
    if (!actor) return;
    setLoading(true);
    apiClient
      .listTeacherClassrooms(actor)
      .then((res) => {
        setClassrooms(res.items);
        if (res.items.length > 0 && res.items[0]) {
          setSelectedClassId(res.items[0].classroom_id);
          setSubject(res.items[0].subject || 'Mathematics');
        }
      })
      .catch((err) => setError(err instanceof ApiError ? err.detail : 'Failed to load classrooms.'))
      .finally(() => setLoading(false));
  }, [actor]);

  useEffect(() => {
    if (!actor || !selectedClassId) return;
    setActiveSheet(null);
    apiClient
      .listClassroomPracticals(actor, selectedClassId)
      .then((res) => setPracticals(res.items))
      .catch((err) => setError(err instanceof ApiError ? err.detail : 'Failed to load practicals.'));
  }, [actor, selectedClassId]);

  const openSheet = async (practicalId: string) => {
    if (!actor) return;
    setError(null);
    setNotice(null);
    try {
      const sheet = await apiClient.getPracticalSheet(actor, practicalId);
      setActiveSheet(sheet);
      const mMap: Record<string, Record<string, string>> = {};
      const rMap: Record<string, string> = {};
      for (const entry of sheet.entries) {
        const perCrit: Record<string, string> = {};
        for (const c of sheet.practical.criteria) {
          const val = entry.criterion_marks[c.criterion_id];
          perCrit[c.criterion_id] = val === null || val === undefined ? '' : String(val);
        }
        mMap[entry.student_profile_id] = perCrit;
        rMap[entry.student_profile_id] = entry.remarks || '';
      }
      setDraftMarks(mMap);
      setDraftRemarks(rMap);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to open assessment sheet.');
    }
  };

  const handleCreatePractical = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor || !selectedClassId) return;
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await apiClient.createPractical(actor, selectedClassId, {
        title: title.trim(),
        subject: subject.trim() || 'Mathematics',
        academic_year: academicYear.trim() || '2026-2027',
        exam_date: examDate,
        criteria,
      });
      setPracticals((prev) => [created, ...prev]);
      setTitle('');
      setNotice(`Practical examination "${created.title}" created (${created.total_max_marks} marks).`);
      await openSheet(created.practical_id);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to create practical assessment.');
    } finally {
      setCreating(false);
    }
  };

  const handleSaveMarks = async (studentProfileId: string, approve: boolean) => {
    if (!actor || !activeSheet) return;
    setSavingStudentId(studentProfileId);
    setError(null);
    setNotice(null);
    try {
      const rawCrit = draftMarks[studentProfileId] || {};
      const parsed: Record<string, number | null> = {};
      for (const c of activeSheet.practical.criteria) {
        const s = (rawCrit[c.criterion_id] ?? '').trim();
        parsed[c.criterion_id] = s === '' ? null : Number(s);
      }
      await apiClient.savePracticalMarks(actor, activeSheet.practical.practical_id, studentProfileId, {
        criterion_marks: parsed,
        remarks: draftRemarks[studentProfileId] || '',
        approve,
      });
      setNotice(
        approve
          ? 'Practical marks approved and saved to the student digital portfolio.'
          : 'Draft practical marks saved (not yet published to student portfolio).'
      );
      await openSheet(activeSheet.practical.practical_id);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to save practical marks.');
    } finally {
      setSavingStudentId(null);
    }
  };

  if (loading) {
    return <LoadingState message="Loading practical examination workspace..." />;
  }

  return (
    <div style={{ display: 'grid', gap: 'var(--space-6)' }}>
      <div className="nm-page-header">
        <div>
          <h1>Practical Examination Marks</h1>
          <p>
            Configure class practical criteria, enter marks against the official roster, and
            explicitly approve results into each student&apos;s permanent digital portfolio.
          </p>
        </div>
        <div style={{ minWidth: '220px' }}>
          <label className="nm-input__label" htmlFor="prac-class-select">
            Select Classroom
          </label>
          <select
            id="prac-class-select"
            className="nm-select"
            value={selectedClassId}
            onChange={(e) => {
              setSelectedClassId(e.target.value);
              const c = classrooms.find((x) => x.classroom_id === e.target.value);
              if (c?.subject) setSubject(c.subject);
            }}
          >
            {classrooms.map((c) => (
              <option key={c.classroom_id} value={c.classroom_id}>
                {c.name} ({c.grade_level})
              </option>
            ))}
          </select>
        </div>
      </div>

      {error && <ErrorBanner message={error} />}
      {notice && <InfoBanner title="Updated" message={notice} />}

      <Card title="Create Practical Assessment" subtitle="Criteria and maximum marks are fully configurable.">
        <form onSubmit={handleCreatePractical}>
          <div className="nm-grid nm-grid--4">
            <Input
              id="prac-title"
              label="Practical Title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Geometry Construction Lab"
              required
            />
            <Input
              id="prac-subject"
              label="Subject"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              required
            />
            <Input
              id="prac-year"
              label="Academic Year"
              value={academicYear}
              onChange={(e) => setAcademicYear(e.target.value)}
              required
            />
            <Input
              id="prac-date"
              label="Examination Date"
              type="date"
              value={examDate}
              onChange={(e) => setExamDate(e.target.value)}
              required
            />
          </div>

          <div style={{ marginTop: 'var(--space-4)', display: 'grid', gap: 'var(--space-2)' }}>
            <strong style={{ fontSize: 'var(--text-sm)' }}>
              Assessment Criteria (Total:{' '}
              {criteria.reduce((s, c) => s + (Number(c.max_marks) || 0), 0)} marks)
            </strong>
            {criteria.map((c, idx) => (
              <div key={c.criterion_id} className="nm-grid nm-grid--3" style={{ alignItems: 'end' }}>
                <Input
                  id={`crit-name-${idx}`}
                  label={`Criterion ${idx + 1}`}
                  value={c.name}
                  onChange={(e) =>
                    setCriteria((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, name: e.target.value } : item))
                    )
                  }
                  required
                />
                <Input
                  id={`crit-max-${idx}`}
                  label="Max Marks"
                  type="number"
                  step="0.5"
                  min="0.5"
                  value={String(c.max_marks)}
                  onChange={(e) =>
                    setCriteria((prev) =>
                      prev.map((item, i) =>
                        i === idx ? { ...item, max_marks: Number(e.target.value) || 0 } : item
                      )
                    )
                  }
                  required
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={criteria.length <= 1}
                  onClick={() => setCriteria((prev) => prev.filter((_, i) => i !== idx))}
                >
                  Remove
                </Button>
              </div>
            ))}
            <div className="nm-actions">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() =>
                  setCriteria((prev) => [
                    ...prev,
                    { criterion_id: `pc${Date.now().toString(36)}`, name: '', max_marks: 5 },
                  ])
                }
              >
                + Add Criterion
              </Button>
              <Button type="submit" variant="primary" disabled={creating || !selectedClassId}>
                {creating ? 'Creating...' : 'Create Practical & Open Sheet'}
              </Button>
            </div>
          </div>
        </form>
      </Card>

      <Card title="Class Practical Assessments">
        {practicals.length === 0 ? (
          <p style={{ color: 'var(--color-text-muted)', margin: 0 }}>
            No practical assessments created for this classroom yet.
          </p>
        ) : (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-3)' }}>
            {practicals.map((p) => (
              <Button
                key={p.practical_id}
                variant={activeSheet?.practical.practical_id === p.practical_id ? 'primary' : 'secondary'}
                size="sm"
                onClick={() => void openSheet(p.practical_id)}
              >
                {p.title} ({p.total_max_marks}m • {p.exam_date})
              </Button>
            ))}
          </div>
        )}
      </Card>

      {activeSheet && (
        <Card
          title={`Assessment Sheet: ${activeSheet.practical.title}`}
          subtitle="Leave a box blank for missing marks (distinct from 0). Approve to publish into student portfolios."
        >
          {activeSheet.entries.length === 0 ? (
            <p style={{ color: 'var(--color-text-muted)', margin: 0 }}>
              No students enrolled in this classroom yet.
            </p>
          ) : (
            <div className="nm-table-wrap">
              <table className="nm-table">
                <thead>
                  <tr>
                    <th>Student &amp; Roll No.</th>
                    {activeSheet.practical.criteria.map((c) => (
                      <th key={c.criterion_id}>
                        {c.name} (/{c.max_marks})
                      </th>
                    ))}
                    <th>Total</th>
                    <th>Remarks</th>
                    <th>Status &amp; Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {activeSheet.entries.map((entry) => {
                    const rowMarks = draftMarks[entry.student_profile_id] || {};
                    const allFilled = activeSheet.practical.criteria.every(
                      (c) => (rowMarks[c.criterion_id] ?? '').trim() !== ''
                    );
                    const liveTotal = allFilled
                      ? activeSheet.practical.criteria.reduce(
                          (sum, c) => sum + (Number(rowMarks[c.criterion_id]) || 0),
                          0
                        )
                      : null;

                    return (
                      <tr key={entry.student_profile_id}>
                        <td>
                          <strong>{entry.student_name}</strong>
                          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                            Roll: {entry.roll_number || 'Unset'} • {entry.student_code}
                          </div>
                        </td>
                        {activeSheet.practical.criteria.map((c) => (
                          <td key={c.criterion_id}>
                            <input
                              type="number"
                              step="0.5"
                              min="0"
                              max={c.max_marks}
                              className="nm-input"
                              style={{ width: '74px', padding: '4px 6px' }}
                              placeholder="—"
                              value={rowMarks[c.criterion_id] ?? ''}
                              onChange={(e) =>
                                setDraftMarks((prev) => ({
                                  ...prev,
                                  [entry.student_profile_id]: {
                                    ...(prev[entry.student_profile_id] || {}),
                                    [c.criterion_id]: e.target.value,
                                  },
                                }))
                              }
                            />
                          </td>
                        ))}
                        <td>
                          <strong>
                            {liveTotal !== null
                              ? `${liveTotal} / ${activeSheet.practical.total_max_marks}`
                              : 'Incomplete'}
                          </strong>
                        </td>
                        <td>
                          <input
                            type="text"
                            className="nm-input"
                            style={{ minWidth: '140px', padding: '4px 6px' }}
                            placeholder="Teacher remarks..."
                            value={draftRemarks[entry.student_profile_id] ?? ''}
                            onChange={(e) =>
                              setDraftRemarks((prev) => ({
                                ...prev,
                                [entry.student_profile_id]: e.target.value,
                              }))
                            }
                          />
                        </td>
                        <td>
                          <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                            <Badge
                              variant={
                                entry.status === 'approved'
                                  ? 'success'
                                  : entry.status === 'draft'
                                    ? 'warning'
                                    : 'neutral'
                              }
                            >
                              {entry.status}
                            </Badge>
                            <div style={{ display: 'flex', gap: '4px' }}>
                              <Button
                                size="sm"
                                variant="secondary"
                                disabled={savingStudentId === entry.student_profile_id}
                                onClick={() => void handleSaveMarks(entry.student_profile_id, false)}
                              >
                                Draft
                              </Button>
                              <Button
                                size="sm"
                                variant="primary"
                                disabled={savingStudentId === entry.student_profile_id}
                                onClick={() => void handleSaveMarks(entry.student_profile_id, true)}
                              >
                                Approve
                              </Button>
                            </div>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
