import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card, Input } from '../../components/ui';
import { EmptyState, ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';
import type {
  AttendanceSheetResponse,
  ClassroomResponse,
  DailyDeskOverviewResponse,
  DailySummaryResponse,
  LessonProgressResponse,
  StudentAttentionSignalResponse,
  TeacherDailyNoteResponse,
  TeacherFollowUpResponse,
  TeacherWorkbenchResponse,
  TimetableEntryResponse,
} from '../../types/api';

type DeskTab =
  | 'overview'
  | 'timetable'
  | 'attendance'
  | 'lessons'
  | 'work_queue'
  | 'attention'
  | 'notes';

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

function nepalTodayIso(): string {
  const now = new Date();
  const nptMs = now.getTime() + (now.getTimezoneOffset() + 345) * 60_000;
  return new Date(nptMs).toISOString().slice(0, 10);
}

function attDraftKey(classroomId: string, date: string): string {
  return `classora_att_draft::${classroomId}::${date}`;
}

export default function TeacherDailyDeskPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const navigate = useNavigate();

  const [activeTab, setActiveTab] = useState<DeskTab>('overview');
  const [selectedDate, setSelectedDate] = useState<string>(nepalTodayIso);
  const [classrooms, setClassrooms] = useState<ClassroomResponse[]>([]);

  // Core Daily Desk data
  const [overview, setOverview] = useState<DailyDeskOverviewResponse | null>(null);
  const [timetable, setTimetable] = useState<TimetableEntryResponse[]>([]);
  const [timetableView, setTimetableView] = useState<'daily' | 'weekly'>('daily');
  const [lessons, setLessons] = useState<LessonProgressResponse[]>([]);
  const [workbench, setWorkbench] = useState<TeacherWorkbenchResponse | null>(null);
  const [signals, setSignals] = useState<StudentAttentionSignalResponse[]>([]);
  const [notes, setNotes] = useState<TeacherDailyNoteResponse[]>([]);
  const [followUps, setFollowUps] = useState<TeacherFollowUpResponse[]>([]);

  // Daily Summary modal/section
  const [summary, setSummary] = useState<DailySummaryResponse | null>(null);
  const [includePrivateInSummary, setIncludePrivateInSummary] = useState(false);

  // Attendance state (with low-connectivity unsaved-changes preservation + retry)
  const [attClassroomId, setAttClassroomId] = useState('');
  const [attSheet, setAttSheet] = useState<AttendanceSheetResponse | null>(null);
  const [attLocalMap, setAttLocalMap] = useState<
    Record<string, { status: 'present' | 'absent' | 'late' | null; note: string }>
  >({});
  const [attDirty, setAttDirty] = useState(false);
  const [attSyncError, setAttSyncError] = useState<string | null>(null);
  const [attSaving, setAttSaving] = useState(false);

  // Form states
  const [ttClassId, setTtClassId] = useState('');
  const [ttDay, setTtDay] = useState<number>(new Date().getDay() === 0 ? 6 : new Date().getDay() - 1);
  const [ttStart, setTtStart] = useState('10:00');
  const [ttEnd, setTtEnd] = useState('10:45');
  const [ttRoom, setTtRoom] = useState('');
  const [ttTopic, setTtTopic] = useState('');

  const [lesClassId, setLesClassId] = useState('');
  const [lesTopic, setLesTopic] = useState('');
  const [lesObj, setLesObj] = useState('');
  const [lesDate, setLesDate] = useState<string>(nepalTodayIso);

  const [noteCategory, setNoteCategory] = useState<TeacherDailyNoteResponse['category']>('observation');
  const [noteContent, setNoteContent] = useState('');
  const [fupTitle, setFupTitle] = useState('');
  const [fupDue, setFupDue] = useState('');

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadCore = useCallback(async () => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const [clsRes, ovRes, ttRes, lesRes, wbRes, sigRes, noteRes, fupRes] = await Promise.all([
        apiClient.listTeacherClassrooms(actor),
        apiClient.getDailyDeskOverview(actor, selectedDate),
        apiClient.listTimetable(actor),
        apiClient.listLessons(actor),
        apiClient.getTeacherWorkbench(actor, { sort: 'newest' }),
        apiClient.listStudentAttentionSignals(actor),
        apiClient.listTeacherNotes(actor),
        apiClient.listFollowUps(actor),
      ]);
      setClassrooms(clsRes.items);
      setOverview(ovRes);
      setTimetable(ttRes.items);
      setLessons(lesRes.items);
      setWorkbench(wbRes);
      setSignals(sigRes.items);
      setNotes(noteRes.items);
      setFollowUps(fupRes.items);

      if (clsRes.items.length > 0 && clsRes.items[0]) {
        const firstId = clsRes.items[0].classroom_id;
        setAttClassroomId((prev) => prev || firstId);
        setTtClassId((prev) => prev || firstId);
        setLesClassId((prev) => prev || firstId);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load Teacher Daily Desk.');
    } finally {
      setLoading(false);
    }
  }, [actor, selectedDate]);

  useEffect(() => {
    void loadCore();
  }, [loadCore]);

  const loadAttendance = useCallback(
    async (classroomId: string, dateStr: string) => {
      if (!actor || !classroomId) return;
      setAttSyncError(null);
      try {
        const sheet = await apiClient.getAttendanceSheet(actor, classroomId, dateStr);
        setAttSheet(sheet);
        // Restore unsaved local draft if a prior save failed due to low connectivity
        const rawDraft = localStorage.getItem(attDraftKey(classroomId, dateStr));
        if (rawDraft) {
          const parsed = JSON.parse(rawDraft) as Record<
            string,
            { status: 'present' | 'absent' | 'late' | null; note: string }
          >;
          setAttLocalMap(parsed);
          setAttDirty(true);
          setAttSyncError('Restored unsaved local attendance changes. Click Retry Save to synchronize.');
        } else {
          const map: Record<string, { status: 'present' | 'absent' | 'late' | null; note: string }> = {};
          for (const e of sheet.entries) {
            map[e.student_profile_id] = { status: e.status, note: e.note || '' };
          }
          setAttLocalMap(map);
          setAttDirty(false);
        }
      } catch (err) {
        setAttSyncError(err instanceof ApiError ? err.detail : 'Failed to load attendance sheet.');
      }
    },
    [actor]
  );

  useEffect(() => {
    if (activeTab === 'attendance' && attClassroomId) {
      void loadAttendance(attClassroomId, selectedDate);
    }
  }, [activeTab, attClassroomId, selectedDate, loadAttendance]);

  const handleSaveAttendance = async () => {
    if (!actor || !attClassroomId || !attSheet) return;
    setAttSaving(true);
    setAttSyncError(null);
    setNotice(null);
    // Preserve draft locally BEFORE network call so low-connectivity failures never lose work
    try {
      localStorage.setItem(attDraftKey(attClassroomId, selectedDate), JSON.stringify(attLocalMap));
    } catch {
      // Ignore storage quota errors
    }
    try {
      const records = attSheet.entries.map((e) => ({
        student_profile_id: e.student_profile_id,
        status: attLocalMap[e.student_profile_id]?.status ?? null,
        note: attLocalMap[e.student_profile_id]?.note ?? '',
      }));
      const saved = await apiClient.saveAttendanceSheet(actor, attClassroomId, selectedDate, {
        records,
        session_status: 'completed',
      });
      localStorage.removeItem(attDraftKey(attClassroomId, selectedDate));
      setAttSheet(saved);
      setAttDirty(false);
      setNotice(`Attendance synchronized for ${saved.classroom_name} (${saved.attendance_date}).`);
      void loadCore();
    } catch (err) {
      setAttSyncError(
        (err instanceof ApiError ? err.detail : 'Network error while saving attendance.') +
          ' Your unsaved changes are preserved locally — click Retry Save when connected.'
      );
    } finally {
      setAttSaving(false);
    }
  };

  const handleMarkAllPresent = () => {
    if (!attSheet) return;
    const next: Record<string, { status: 'present' | 'absent' | 'late' | null; note: string }> = {};
    for (const e of attSheet.entries) {
      next[e.student_profile_id] = {
        status: 'present',
        note: attLocalMap[e.student_profile_id]?.note ?? e.note ?? '',
      };
    }
    setAttLocalMap(next);
    setAttDirty(true);
  };

  const handleAddTimetable = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor || !ttClassId) return;
    setError(null);
    setNotice(null);
    try {
      await apiClient.createTimetableEntry(actor, {
        classroom_id: ttClassId,
        day_of_week: ttDay,
        start_time: ttStart,
        end_time: ttEnd,
        room: ttRoom.trim(),
        lesson_topic: ttTopic.trim(),
      });
      setTtTopic('');
      setNotice('Timetable entry saved.');
      await loadCore();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to save timetable entry.');
    }
  };

  const handleAddLesson = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor || !lesClassId || !lesTopic.trim()) return;
    setError(null);
    setNotice(null);
    try {
      await apiClient.createLesson(actor, {
        classroom_id: lesClassId,
        topic: lesTopic.trim(),
        learning_objective: lesObj.trim(),
        planned_date: lesDate,
      });
      setLesTopic('');
      setLesObj('');
      setNotice('Lesson plan added.');
      await loadCore();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to add lesson.');
    }
  };

  const handleSignalAction = async (
    sig: StudentAttentionSignalResponse,
    action: 'acknowledged' | 'dismissed' | 'followup_created'
  ) => {
    if (!actor) return;
    setError(null);
    setNotice(null);
    try {
      await apiClient.actOnAttentionSignal(actor, {
        student_profile_id: sig.student_profile_id,
        classroom_id: sig.classroom_id,
        signal_key: sig.signal_key,
        action,
        followup_title:
          action === 'followup_created'
            ? `Follow up with ${sig.student_name} (${sig.classroom_name})`
            : undefined,
        followup_due_date: action === 'followup_created' ? selectedDate : undefined,
      });
      setNotice(
        action === 'followup_created'
          ? `Follow-up created for ${sig.student_name}.`
          : `Signal marked as ${action}.`
      );
      await loadCore();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to update signal.');
    }
  };

  const handleLoadSummary = async (includePriv: boolean) => {
    if (!actor) return;
    setIncludePrivateInSummary(includePriv);
    try {
      const res = await apiClient.getDailySummary(actor, selectedDate, includePriv);
      setSummary(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load daily summary.');
    }
  };

  const selectedWeekdayIndex = useMemo(() => {
    const dt = new Date(`${selectedDate}T00:00:00`);
    const jsDay = dt.getDay();
    return jsDay === 0 ? 6 : jsDay - 1;
  }, [selectedDate]);

  const filteredTimetable = useMemo(() => {
    if (timetableView === 'weekly') return timetable;
    return timetable.filter((t) => t.day_of_week === selectedWeekdayIndex);
  }, [timetable, timetableView, selectedWeekdayIndex]);

  if (loading && !overview) {
    return <LoadingState message="Loading Teacher Daily Desk..." />;
  }

  return (
    <div style={{ display: 'grid', gap: 'var(--space-5)' }}>
      {/* Header */}
      <div className="nm-page-header">
        <div>
          <h1>Teacher Daily Desk</h1>
          <p>
            {overview ? `${overview.day_name}, ${overview.date} (Asia/Kathmandu)` : selectedDate} —
            Your daily classes, attendance, lessons, student signals, and review queue.
          </p>
        </div>
        <div className="nm-actions" style={{ alignItems: 'center' }}>
          <input
            aria-label="Select desk date"
            type="date"
            className="nm-input__field"
            style={{ width: '160px' }}
            value={selectedDate}
            onChange={(e) => setSelectedDate(e.target.value)}
          />
          <Button variant="secondary" size="sm" onClick={() => void handleLoadSummary(includePrivateInSummary)}>
            Daily Summary
          </Button>
          <Button variant="primary" size="sm" onClick={() => navigate('/teacher/assignments/new')}>
            + Assignment
          </Button>
        </div>
      </div>

      {/* Responsive 7-Section Daily Desk Navigation */}
      <nav
        aria-label="Teacher Daily Desk sections"
        style={{
          display: 'flex',
          gap: 'var(--space-2)',
          flexWrap: 'wrap',
          borderBottom: '1px solid var(--color-border)',
          paddingBottom: 'var(--space-3)',
        }}
      >
        {(
          [
            ['overview', 'Overview'],
            ['timetable', 'Timetable'],
            ['attendance', 'Attendance'],
            ['lessons', 'Lesson Progress'],
            ['work_queue', `Work Queue (${workbench?.awaiting_teacher_review ?? 0})`],
            ['attention', `Student Attention (${overview?.metrics.students_needing_attention ?? 0})`],
            ['notes', `Notes & Follow-Ups (${overview?.metrics.open_follow_ups ?? 0})`],
          ] as [DeskTab, string][]
        ).map(([tabKey, label]) => (
          <Button
            key={tabKey}
            size="sm"
            variant={activeTab === tabKey ? 'primary' : 'secondary'}
            onClick={() => setActiveTab(tabKey)}
          >
            {label}
          </Button>
        ))}
      </nav>

      {error && <ErrorBanner message={error} onRetry={() => void loadCore()} />}
      {notice && <InfoBanner title="Updated" message={notice} />}

      {/* Printable Daily Summary Panel */}
      {summary && (
        <Card
          title={`Daily Summary — ${summary.day_name}, ${summary.date} (Asia/Kathmandu)`}
          subtitle="Clean end-of-day summary. Private teacher notes are excluded unless explicitly opted in."
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 'var(--space-3)', marginBottom: 'var(--space-4)' }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: 'var(--text-sm)' }}>
              <input
                type="checkbox"
                checked={includePrivateInSummary}
                onChange={(e) => void handleLoadSummary(e.target.checked)}
              />
              Include private teacher notes in printable summary
            </label>
            <div className="nm-actions">
              <Button size="sm" variant="primary" onClick={() => window.print()}>
                Print Summary
              </Button>
              <Button size="sm" variant="secondary" onClick={() => setSummary(null)}>
                Close
              </Button>
            </div>
          </div>
          <div className="nm-grid nm-grid--4" style={{ marginBottom: 'var(--space-4)' }}>
            <div><strong>Classes Scheduled:</strong> {summary.metrics.todays_classes_count}</div>
            <div>
              <strong>Attendance Done:</strong> {summary.metrics.attendance_completed_today}/
              {summary.metrics.attendance_total_classes_today}
            </div>
            <div><strong>Lessons Completed Today:</strong> {summary.lessons_completed_today.length}</div>
            <div><strong>Awaiting Review:</strong> {summary.metrics.assignments_awaiting_review}</div>
          </div>
          {summary.include_private_notes && summary.private_notes.length > 0 && (
            <div style={{ marginTop: 'var(--space-3)' }}>
              <strong>Private Notes ({summary.private_notes.length}):</strong>
              <ul style={{ margin: '6px 0 0', paddingLeft: '20px', fontSize: 'var(--text-sm)' }}>
                {summary.private_notes.map((n) => (
                  <li key={n.note_id}>[{n.category}] {n.content}</li>
                ))}
              </ul>
            </div>
          )}
        </Card>
      )}

      {/* TAB 1: OVERVIEW & WHAT NEEDS YOUR ATTENTION */}
      {activeTab === 'overview' && overview && (
        <div style={{ display: 'grid', gap: 'var(--space-5)' }}>
          <div className="nm-grid nm-grid--4">
            <Card>
              <div className="nm-stat-label">Today&apos;s Classes</div>
              <div className="nm-stat-value">{overview.metrics.todays_classes_count}</div>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                {overview.metrics.total_enrolled_today} enrolled students
              </div>
            </Card>
            <Card>
              <div className="nm-stat-label">Attendance Recorded</div>
              <div className="nm-stat-value">
                {overview.metrics.attendance_completed_today}/
                {overview.metrics.attendance_total_classes_today}
              </div>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                Classes marked today
              </div>
            </Card>
            <Card>
              <div className="nm-stat-label">Work Queue</div>
              <div className="nm-stat-value">{overview.metrics.assignments_awaiting_review}</div>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                {overview.metrics.pending_submissions} pending • {overview.metrics.upcoming_deadlines_count} deadlines
              </div>
            </Card>
            <Card>
              <div className="nm-stat-label">Lessons &amp; Follow-Ups</div>
              <div className="nm-stat-value">
                {overview.metrics.lessons_completed}/{overview.metrics.lessons_planned}
              </div>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                {overview.metrics.students_needing_attention} signals • {overview.metrics.open_follow_ups} follow-ups
              </div>
            </Card>
          </div>

          <Card
            title="What Needs Your Attention"
            subtitle="Prioritized using transparent classroom rules (attendance, pending reviews, overdue follow-ups, deadlines, learning signals, and incomplete lessons)."
          >
            {overview.what_needs_attention.length === 0 ? (
              <EmptyState
                title="All Caught Up"
                description="No urgent attendance, review, deadline, or follow-up items require attention right now."
              />
            ) : (
              <div style={{ display: 'grid', gap: 'var(--space-3)' }}>
                {overview.what_needs_attention.map((item, idx) => (
                  <div
                    key={`${item.category}-${idx}`}
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      flexWrap: 'wrap',
                      gap: 'var(--space-3)',
                      padding: 'var(--space-3)',
                      borderRadius: 'var(--radius-md)',
                      border: '1px solid var(--color-border)',
                    }}
                  >
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
                        <Badge variant={item.priority_rank <= 2 ? 'warning' : 'neutral'} size="sm">
                          Priority {item.priority_rank}
                        </Badge>
                        <strong>{item.title}</strong>
                      </div>
                      <div style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-muted)', marginTop: '4px' }}>
                        {item.reason}
                      </div>
                    </div>
                    <Button
                      size="sm"
                      variant="primary"
                      onClick={() => {
                        if (item.classroom_id) setAttClassroomId(item.classroom_id);
                        setActiveTab(item.target_tab);
                      }}
                    >
                      Open
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}

      {/* TAB 2: TIMETABLE */}
      {activeTab === 'timetable' && (
        <div style={{ display: 'grid', gap: 'var(--space-5)' }}>
          <Card title="Add Timetable Entry (Asia/Kathmandu)" subtitle="Overlapping schedules for your classes are prevented automatically.">
            {classrooms.length === 0 ? (
              <EmptyState
                title="No Classrooms Yet"
                description="Create a classroom first before adding timetable entries."
                action={<Button variant="primary" onClick={() => navigate('/teacher/classrooms')}>Go to Classrooms</Button>}
              />
            ) : (
              <form onSubmit={(e) => void handleAddTimetable(e)} style={{ display: 'grid', gap: 'var(--space-3)' }}>
                <div className="nm-grid nm-grid--4">
                  <div className="nm-input-group">
                    <label className="nm-input__label" htmlFor="tt-class">Classroom</label>
                    <select id="tt-class" className="nm-select" value={ttClassId} onChange={(e) => setTtClassId(e.target.value)}>
                      {classrooms.map((c) => (
                        <option key={c.classroom_id} value={c.classroom_id}>{c.name} ({c.grade_level})</option>
                      ))}
                    </select>
                  </div>
                  <div className="nm-input-group">
                    <label className="nm-input__label" htmlFor="tt-day">Day</label>
                    <select id="tt-day" className="nm-select" value={ttDay} onChange={(e) => setTtDay(Number(e.target.value))}>
                      {WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
                    </select>
                  </div>
                  <Input id="tt-start" label="Start Time (NPT)" type="time" value={ttStart} onChange={(e) => setTtStart(e.target.value)} required />
                  <Input id="tt-end" label="End Time (NPT)" type="time" value={ttEnd} onChange={(e) => setTtEnd(e.target.value)} required />
                </div>
                <div className="nm-grid nm-grid--3" style={{ alignItems: 'end' }}>
                  <Input id="tt-room" label="Room / Location" value={ttRoom} onChange={(e) => setTtRoom(e.target.value)} placeholder="e.g. Room 204" />
                  <Input id="tt-topic" label="Lesson Topic" value={ttTopic} onChange={(e) => setTtTopic(e.target.value)} placeholder="e.g. Equivalent Fractions" />
                  <Button type="submit" variant="primary">Add to Timetable</Button>
                </div>
              </form>
            )}
          </Card>

          <Card
            title={`Timetable (${timetableView === 'daily' ? WEEKDAYS[selectedWeekdayIndex] : 'Full Week'} — Asia/Kathmandu)`}
            footer={
              <div className="nm-actions">
                <Button size="sm" variant={timetableView === 'daily' ? 'primary' : 'secondary'} onClick={() => setTimetableView('daily')}>Daily View</Button>
                <Button size="sm" variant={timetableView === 'weekly' ? 'primary' : 'secondary'} onClick={() => setTimetableView('weekly')}>Weekly View</Button>
              </div>
            }
          >
            {filteredTimetable.length === 0 ? (
              <EmptyState title="No Classes Scheduled" description="Add schedule entries above to populate your daily and weekly timetable." />
            ) : (
              <div className="nm-table-wrap">
                <table className="nm-table">
                  <thead>
                    <tr>
                      <th>Day &amp; Time (NPT)</th>
                      <th>Classroom</th>
                      <th>Subject</th>
                      <th>Topic &amp; Room</th>
                      <th>Status</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredTimetable.map((item) => (
                      <tr key={item.entry_id}>
                        <td><strong>{item.day_name}</strong> • {item.start_time}–{item.end_time}</td>
                        <td>{item.classroom_name} ({item.enrolled_count})</td>
                        <td>{item.subject}</td>
                        <td>{item.lesson_topic || '—'} {item.room ? `(${item.room})` : ''}</td>
                        <td><Badge variant={item.status === 'completed' ? 'success' : 'neutral'}>{item.status}</Badge></td>
                        <td>
                          <div style={{ display: 'flex', gap: '6px' }}>
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => {
                                setAttClassroomId(item.classroom_id);
                                setActiveTab('attendance');
                              }}
                            >
                              Attendance
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={async () => {
                                if (!actor) return;
                                await apiClient.deleteTimetableEntry(actor, item.entry_id);
                                await loadCore();
                              }}
                            >
                              Remove
                            </Button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}

      {/* TAB 3: CLASSROOM ATTENDANCE */}
      {activeTab === 'attendance' && (
        <Card
          title="Classroom Attendance"
          subtitle="Missing records remain Unrecorded (never treated as Absent). Unsaved edits are preserved locally if connectivity drops."
        >
          <div className="nm-actions" style={{ marginBottom: 'var(--space-4)', justifyContent: 'space-between', flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', gap: 'var(--space-3)', flexWrap: 'wrap', alignItems: 'center' }}>
              <select
                aria-label="Attendance classroom"
                className="nm-select"
                style={{ minWidth: '220px' }}
                value={attClassroomId}
                onChange={(e) => setAttClassroomId(e.target.value)}
              >
                {classrooms.map((c) => (
                  <option key={c.classroom_id} value={c.classroom_id}>{c.name} ({c.grade_level})</option>
                ))}
              </select>
              {attSheet && (
                <Badge variant={attSheet.session_status === 'completed' ? 'success' : 'warning'}>
                  {attSheet.session_status} • {attSheet.present_count}P / {attSheet.absent_count}A / {attSheet.late_count}L / {attSheet.unrecorded_count} unrecorded
                </Badge>
              )}
            </div>
            <div className="nm-actions">
              <Button size="sm" variant="secondary" onClick={handleMarkAllPresent} disabled={!attSheet || attSheet.entries.length === 0}>
                Mark All Present
              </Button>
              <Button size="sm" variant="primary" onClick={() => void handleSaveAttendance()} disabled={attSaving || !attSheet}>
                {attSaving ? 'Saving...' : attSyncError ? 'Retry Save Attendance' : 'Save Attendance'}
              </Button>
            </div>
          </div>

          {attSyncError && <ErrorBanner message={attSyncError} onRetry={() => void handleSaveAttendance()} />}
          {attDirty && !attSyncError && (
            <InfoBanner title="Unsaved Attendance Changes" message="Click Save Attendance to record these updates." />
          )}

          {!attSheet || attSheet.entries.length === 0 ? (
            <EmptyState title="No Enrolled Students" description="Select a classroom with enrolled students to record attendance." />
          ) : (
            <div className="nm-table-wrap">
              <table className="nm-table">
                <thead>
                  <tr>
                    <th>Roll No.</th>
                    <th>Student</th>
                    <th>Attendance Status</th>
                    <th>Optional Note</th>
                  </tr>
                </thead>
                <tbody>
                  {attSheet.entries.map((stu) => {
                    const cur = attLocalMap[stu.student_profile_id] ?? { status: stu.status, note: stu.note };
                    return (
                      <tr key={stu.student_profile_id}>
                        <td>{stu.roll_number || '—'}</td>
                        <td>
                          <strong>{stu.student_name}</strong>
                          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>{stu.student_id}</div>
                        </td>
                        <td>
                          <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                            {(['present', 'absent', 'late'] as const).map((st) => (
                              <Button
                                key={st}
                                size="sm"
                                variant={cur.status === st ? 'primary' : 'secondary'}
                                onClick={() => {
                                  setAttLocalMap((prev) => ({
                                    ...prev,
                                    [stu.student_profile_id]: { ...cur, status: st },
                                  }));
                                  setAttDirty(true);
                                }}
                              >
                                {st.charAt(0).toUpperCase() + st.slice(1)}
                              </Button>
                            ))}
                          </div>
                        </td>
                        <td>
                          <input
                            type="text"
                            className="nm-input__field"
                            placeholder="Optional note..."
                            value={cur.note}
                            onChange={(e) => {
                              setAttLocalMap((prev) => ({
                                ...prev,
                                [stu.student_profile_id]: { ...cur, note: e.target.value },
                              }));
                              setAttDirty(true);
                            }}
                          />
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

      {/* TAB 4: LESSON PROGRESS */}
      {activeTab === 'lessons' && (
        <div style={{ display: 'grid', gap: 'var(--space-5)' }}>
          <Card title="Plan Classroom Lesson">
            <form onSubmit={(e) => void handleAddLesson(e)} style={{ display: 'grid', gap: 'var(--space-3)' }}>
              <div className="nm-grid nm-grid--3">
                <div className="nm-input-group">
                  <label className="nm-input__label" htmlFor="les-cls">Classroom</label>
                  <select id="les-cls" className="nm-select" value={lesClassId} onChange={(e) => setLesClassId(e.target.value)}>
                    {classrooms.map((c) => <option key={c.classroom_id} value={c.classroom_id}>{c.name}</option>)}
                  </select>
                </div>
                <Input id="les-topic" label="Topic / Chapter" value={lesTopic} onChange={(e) => setLesTopic(e.target.value)} placeholder="e.g. Equivalent Fractions" required />
                <Input id="les-date" label="Planned Teaching Date" type="date" value={lesDate} onChange={(e) => setLesDate(e.target.value)} required />
              </div>
              <div className="nm-grid nm-grid--2" style={{ alignItems: 'end' }}>
                <Input id="les-obj" label="Learning Objective" value={lesObj} onChange={(e) => setLesObj(e.target.value)} placeholder="Students can simplify and compare fractions..." />
                <Button type="submit" variant="primary">Add Lesson Plan</Button>
              </div>
            </form>
          </Card>

          <Card title="Lesson Progress Tracker">
            {lessons.length === 0 ? (
              <EmptyState title="No Lessons Planned" description="Add your upcoming lesson topics above to track planned vs. completed progress." />
            ) : (
              <div className="nm-table-wrap">
                <table className="nm-table">
                  <thead>
                    <tr>
                      <th>Topic &amp; Objective</th>
                      <th>Classroom</th>
                      <th>Planned Date</th>
                      <th>Completed Date</th>
                      <th>Status</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {lessons.map((l) => (
                      <tr key={l.lesson_id}>
                        <td>
                          <strong>{l.topic}</strong>
                          {l.learning_objective && (
                            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>{l.learning_objective}</div>
                          )}
                        </td>
                        <td>{l.classroom_name}</td>
                        <td>{l.planned_date}</td>
                        <td>{l.completed_date || '—'}</td>
                        <td>
                          <Badge variant={l.status === 'completed' ? 'success' : l.status === 'in_progress' ? 'warning' : 'neutral'}>
                            {l.status.replace(/_/g, ' ')}
                          </Badge>
                        </td>
                        <td>
                          <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                            {l.status !== 'completed' && (
                              <Button
                                size="sm"
                                variant="primary"
                                onClick={async () => {
                                  if (!actor) return;
                                  await apiClient.updateLesson(actor, l.lesson_id, { status: 'completed' });
                                  await loadCore();
                                }}
                              >
                                Complete
                              </Button>
                            )}
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={async () => {
                                if (!actor) return;
                                const nextDay = new Date(`${l.planned_date}T00:00:00`);
                                nextDay.setDate(nextDay.getDate() + 1);
                                await apiClient.updateLesson(actor, l.lesson_id, {
                                  planned_date: nextDay.toISOString().slice(0, 10),
                                  status: l.status === 'completed' ? 'in_progress' : l.status,
                                });
                                setNotice(`Rescheduled "${l.topic}" to ${nextDay.toISOString().slice(0, 10)}.`);
                                await loadCore();
                              }}
                            >
                              +1 Day
                            </Button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}

      {/* TAB 5: CONSOLIDATED WORK QUEUE */}
      {activeTab === 'work_queue' && workbench && (
        <Card
          title={`Consolidated Assessment Queue (${workbench.inbox_total})`}
          subtitle="AI evaluations remain provisional recommendations until you inspect, edit, and approve."
        >
          {workbench.inbox.length === 0 ? (
            <EmptyState title="No Submissions in Queue" description="Student assignment submissions will appear here for teacher review." />
          ) : (
            <div className="nm-table-wrap">
              <table className="nm-table">
                <thead>
                  <tr>
                    <th>Student</th>
                    <th>Assignment &amp; Classroom</th>
                    <th>Status</th>
                    <th>AI Suggested / Approved</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {workbench.inbox.map((item) => (
                    <tr key={item.submission_id}>
                      <td><strong>{item.student_name}</strong></td>
                      <td>
                        {item.assignment_title}
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                          {item.classroom_name || 'Classroom'} {item.is_late ? '• Late' : ''}
                        </div>
                      </td>
                      <td><Badge variant={item.review_status === 'released' ? 'success' : 'warning'}>{item.review_status}</Badge></td>
                      <td>
                        {item.confirmed_marks !== null
                          ? `${item.confirmed_marks}/${item.max_marks} (Approved)`
                          : item.provisional_marks !== null
                            ? `${item.provisional_marks}/${item.max_marks} (Provisional)`
                            : 'Needs review'}
                      </td>
                      <td>
                        <Button size="sm" variant="primary" onClick={() => navigate(`/teacher/review/${item.submission_id}`)}>
                          Review
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {/* TAB 6: EXPLAINABLE STUDENT ATTENTION */}
      {activeTab === 'attention' && (
        <Card
          title="Student Attention & Learning Signals"
          subtitle="Evidence-based support signals derived from recorded attendance, assignments, and deterministic step verification."
        >
          {signals.length === 0 ? (
            <EmptyState
              title="No Support Signals Right Now"
              description="Signals appear only when concrete classroom evidence (repeated absences, missing work, misconceptions, or declining approved scores) is recorded."
            />
          ) : (
            <div style={{ display: 'grid', gap: 'var(--space-4)' }}>
              {signals.map((sig) => (
                <div
                  key={sig.signal_key}
                  style={{
                    padding: 'var(--space-4)',
                    borderRadius: 'var(--radius-md)',
                    border: '1px solid var(--color-border)',
                    display: 'grid',
                    gap: 'var(--space-2)',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 'var(--space-2)' }}>
                    <div>
                      <strong>{sig.student_name}</strong> ({sig.classroom_name}) •{' '}
                      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>{sig.period}</span>
                    </div>
                    <Badge variant={sig.teacher_status === 'open' ? 'warning' : 'success'}>
                      {sig.teacher_status}
                    </Badge>
                  </div>
                  <div style={{ fontSize: 'var(--text-sm)' }}><strong>Observed evidence:</strong> {sig.observed_evidence}</div>
                  <div style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-muted)' }}><strong>Why surfaced:</strong> {sig.why_surfaced}</div>
                  <div style={{ fontSize: 'var(--text-sm)' }}><strong>Suggested action:</strong> {sig.suggested_action}</div>
                  <div className="nm-actions" style={{ marginTop: 'var(--space-2)' }}>
                    <Button size="sm" variant="primary" onClick={() => void handleSignalAction(sig, 'followup_created')}>
                      Create Follow-Up
                    </Button>
                    <Button size="sm" variant="secondary" onClick={() => void handleSignalAction(sig, 'acknowledged')}>
                      Acknowledge
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => void handleSignalAction(sig, 'dismissed')}>
                      Dismiss
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      {/* TAB 7: PRIVATE TEACHER NOTES & FOLLOW-UPS */}
      {activeTab === 'notes' && (
        <div className="nm-grid nm-grid--2">
          <Card title="Private Daily Teacher Notes" subtitle="Visible only to you unless explicitly included in a summary.">
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!actor || !noteContent.trim()) return;
                await apiClient.createTeacherNote(actor, {
                  content: noteContent.trim(),
                  category: noteCategory,
                  note_date: selectedDate,
                });
                setNoteContent('');
                await loadCore();
              }}
              style={{ display: 'grid', gap: 'var(--space-3)', marginBottom: 'var(--space-4)' }}
            >
              <select
                aria-label="Note category"
                className="nm-select"
                value={noteCategory}
                onChange={(e) => setNoteCategory(e.target.value as TeacherDailyNoteResponse['category'])}
              >
                <option value="observation">Classroom Observation</option>
                <option value="revision">Topic Needing Revision</option>
                <option value="student_support">Individual Student Support</option>
                <option value="guardian_followup">Guardian Communication</option>
                <option value="lesson_prep">Next Lesson Preparation</option>
                <option value="general">General</option>
              </select>
              <textarea
                className="nm-textarea"
                rows={3}
                placeholder="Write a private classroom observation or reminder..."
                value={noteContent}
                onChange={(e) => setNoteContent(e.target.value)}
                required
              />
              <Button type="submit" variant="primary" size="sm">Save Private Note</Button>
            </form>

            {notes.length === 0 ? (
              <p style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-muted)' }}>No private notes yet.</p>
            ) : (
              <div style={{ display: 'grid', gap: 'var(--space-2)' }}>
                {notes.map((n) => (
                  <div key={n.note_id} style={{ padding: 'var(--space-3)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px' }}>
                      <Badge variant="neutral" size="sm">{n.category.replace(/_/g, ' ')}</Badge>
                      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>{n.note_date}</span>
                    </div>
                    <p style={{ margin: '0 0 6px', fontSize: 'var(--text-sm)' }}>{n.content}</p>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={async () => {
                        if (!actor) return;
                        await apiClient.deleteTeacherNote(actor, n.note_id);
                        await loadCore();
                      }}
                    >
                      Delete
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card title="Teacher Follow-Up Actions" subtitle="Track outstanding responsibilities and student follow-ups.">
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!actor || !fupTitle.trim()) return;
                await apiClient.createFollowUp(actor, {
                  title: fupTitle.trim(),
                  due_date: fupDue || null,
                });
                setFupTitle('');
                setFupDue('');
                await loadCore();
              }}
              style={{ display: 'grid', gap: 'var(--space-3)', marginBottom: 'var(--space-4)' }}
            >
              <Input id="fup-title" label="Follow-Up Action" value={fupTitle} onChange={(e) => setFupTitle(e.target.value)} placeholder="e.g. Prepare equivalent fractions revision sheet" required />
              <Input id="fup-due" label="Due Date (Optional)" type="date" value={fupDue} onChange={(e) => setFupDue(e.target.value)} />
              <Button type="submit" variant="primary" size="sm">Add Follow-Up</Button>
            </form>

            {followUps.length === 0 ? (
              <p style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-muted)' }}>No follow-up actions yet.</p>
            ) : (
              <div style={{ display: 'grid', gap: 'var(--space-2)' }}>
                {followUps.map((f) => (
                  <div
                    key={f.followup_id}
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 'var(--space-2)',
                      padding: 'var(--space-3)',
                      border: '1px solid var(--color-border)',
                      borderRadius: 'var(--radius-md)',
                    }}
                  >
                    <div>
                      <strong style={{ textDecoration: f.status === 'completed' ? 'line-through' : 'none' }}>
                        {f.title}
                      </strong>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                        {f.due_date ? `Due ${f.due_date}` : 'No due date'} • {f.status}
                      </div>
                    </div>
                    <Button
                      size="sm"
                      variant={f.status === 'completed' ? 'secondary' : 'primary'}
                      onClick={async () => {
                        if (!actor) return;
                        await apiClient.updateFollowUp(actor, f.followup_id, {
                          status: f.status === 'completed' ? 'open' : 'completed',
                        });
                        await loadCore();
                      }}
                    >
                      {f.status === 'completed' ? 'Reopen' : 'Complete'}
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
