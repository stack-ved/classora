import React, { useEffect, useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card, Input } from '../../components/ui';
import { ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';
import type { StudentPortfolioResponse, StudentProfileResponse } from '../../types/api';

export default function StudentPortfolioPage(): React.ReactElement {
  const { user, fullName: authFullName } = useAuth();
  const { actor } = useDemoAuth();
  const [profile, setProfile] = useState<StudentProfileResponse | null>(null);
  const [portfolio, setPortfolio] = useState<StudentPortfolioResponse | null>(null);
  const [selectedYear, setSelectedYear] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [uploadingPhoto, setUploadingPhoto] = useState(false);
  const [photoPreviewUrl, setPhotoPreviewUrl] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // Identity form state
  const [fullName, setFullName] = useState('');
  const [rollNumber, setRollNumber] = useState('');
  const [academicLevel, setAcademicLevel] = useState('');
  const [className, setClassName] = useState('');
  const [section, setSection] = useState('');
  const [academicYear, setAcademicYear] = useState('2026-2027');
  const [institution, setInstitution] = useState('');
  const [admissionNumber, setAdmissionNumber] = useState('');

  const googleAvatarUrl =
    (user?.user_metadata?.avatar_url as string | undefined) ||
    (user?.user_metadata?.picture as string | undefined) ||
    null;

  const loadData = async (year?: string) => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const [prof, port] = await Promise.all([
        apiClient.getMyStudentProfile(actor),
        apiClient.getMyDigitalPortfolio(actor, year || undefined),
      ]);
      setProfile(prof);
      setPortfolio(port);
      setSelectedYear(port.selected_academic_year);
      setFullName(prof.full_name || authFullName || prof.display_name || '');
      setRollNumber(prof.roll_number || '');
      setAcademicLevel(prof.academic_level || '');
      setClassName(prof.class_name || '');
      setSection(prof.section || '');
      setAcademicYear(prof.academic_year || '2026-2027');
      setInstitution(prof.institution || '');
      setAdmissionNumber(prof.admission_number || '');

      if (prof.has_uploaded_photo) {
        apiClient
          .fetchStudentPhotoBlob(actor, prof.profile_id)
          .then((blob) => setPhotoPreviewUrl(URL.createObjectURL(blob)))
          .catch(() => setPhotoPreviewUrl(prof.photo_url || googleAvatarUrl));
      } else {
        setPhotoPreviewUrl(prof.photo_url || googleAvatarUrl);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load your digital portfolio.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, [actor]);

  const handleSaveIdentity = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor) return;
    setSaving(true);
    setError(null);
    setSuccess(null);
    try {
      const updated = await apiClient.updateMyStudentProfile(actor, {
        full_name: fullName.trim(),
        roll_number: rollNumber.trim(),
        academic_level: academicLevel.trim() || null,
        class_name: className.trim(),
        section: section.trim() || null,
        academic_year: academicYear.trim() || '2026-2027',
        institution: institution.trim() || 'Classora Academy',
        admission_number: admissionNumber.trim() || null,
        photo_url: googleAvatarUrl,
      });
      setProfile(updated);
      setSuccess('Student profile saved. Share your Student ID with your teacher to be enrolled.');
      await loadData(selectedYear);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to save student identity.');
    } finally {
      setSaving(false);
    }
  };

  const handlePhotoUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!actor || !file) return;
    setUploadingPhoto(true);
    setError(null);
    try {
      const updated = await apiClient.uploadMyStudentPhoto(actor, file);
      setProfile(updated);
      setPhotoPreviewUrl(URL.createObjectURL(file));
      setSuccess('Profile photo updated securely.');
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to upload profile photo.');
    } finally {
      setUploadingPhoto(false);
    }
  };

  const handleCopyStudentId = () => {
    const idToCopy = profile?.public_student_id || profile?.student_code;
    if (!idToCopy) return;
    void navigator.clipboard?.writeText(idToCopy);
    setCopiedId(true);
    window.setTimeout(() => setCopiedId(false), 2000);
  };

  const handleDownloadMyReport = async () => {
    if (!actor) return;
    setError(null);
    try {
      const blob = await apiClient.downloadMyStudentReportPdf(actor, selectedYear || undefined);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `classora_my_academic_report_${selectedYear || 'all'}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to download your academic report.');
    }
  };

  if (loading && !portfolio) {
    return <LoadingState message="Loading your digital academic portfolio..." />;
  }

  return (
    <div style={{ display: 'grid', gap: 'var(--space-6)' }}>
      <div className="nm-page-header">
        <div>
          <h1>My Digital Portfolio &amp; Student Identity</h1>
          <p>
            Your permanent academic record across assignments, practical examinations, and
            academic years. Only teacher-approved marks appear as final results.
          </p>
        </div>
        <div className="nm-actions" style={{ alignItems: 'flex-end' }}>
          <Button variant="primary" size="sm" onClick={() => void handleDownloadMyReport()}>
            Download Student Report
          </Button>
          {portfolio && portfolio.available_academic_years.length > 0 && (
            <div style={{ minWidth: '180px' }}>
              <label className="nm-input__label" htmlFor="stu-port-year">
                Academic Year
              </label>
              <select
                id="stu-port-year"
                className="nm-select"
                value={selectedYear}
                onChange={(e) => {
                  setSelectedYear(e.target.value);
                  void loadData(e.target.value);
                }}
              >
                {portfolio.available_academic_years.map((yr) => (
                  <option key={yr} value={yr}>
                    {yr}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      </div>

      {error && <ErrorBanner message={error} />}
      {success && <InfoBanner title="Identity Updated" message={success} />}
      {profile && !profile.is_identity_complete && (
        <InfoBanner
          title="Complete Your Student Identity Before Submitting Assignments"
          message={`Required fields missing: ${(profile.missing_identity_fields ?? []).join(', ')}.`}
        />
      )}

      <Card
        title="Section A: Verified Student Identity & Permanent Student ID"
        subtitle={`Share your Student ID (${profile?.public_student_id || profile?.student_code || 'Assigning...'}) with your teacher for classroom enrollment.`}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 'var(--space-4)',
            flexWrap: 'wrap',
            marginBottom: 'var(--space-4)',
            padding: 'var(--space-3)',
            borderRadius: 'var(--radius-md)',
            border: '1px solid var(--color-border)',
          }}
        >
          {photoPreviewUrl ? (
            <img
              src={photoPreviewUrl}
              alt="Student profile"
              style={{
                width: '64px',
                height: '64px',
                borderRadius: '50%',
                objectFit: 'cover',
                border: '2px solid var(--color-border)',
              }}
            />
          ) : (
            <div
              style={{
                width: '64px',
                height: '64px',
                borderRadius: '50%',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                background: 'var(--color-primary-subtle)',
                fontWeight: 700,
                fontSize: '1.25rem',
              }}
            >
              {(fullName || 'S').slice(0, 1).toUpperCase()}
            </div>
          )}
          <div style={{ flex: 1, minWidth: '200px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)', flexWrap: 'wrap' }}>
              <strong>Student ID:</strong>
              <code style={{ fontSize: 'var(--text-base)', fontWeight: 700 }}>
                {profile?.public_student_id || profile?.student_code}
              </code>
              <Button type="button" size="sm" variant="secondary" onClick={handleCopyStudentId}>
                {copiedId ? 'Copied!' : 'Copy ID'}
              </Button>
            </div>
            {(profile?.email || user?.email) && (
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)', marginTop: '4px' }}>
                Authenticated Email (read-only): {profile?.email || user?.email}
              </div>
            )}
          </div>
          <div>
            <label className="nm-input__label" htmlFor="stu-photo-upload">
              {uploadingPhoto ? 'Uploading Photo...' : 'Upload / Replace Photo (PNG/JPEG)'}
            </label>
            <input
              id="stu-photo-upload"
              type="file"
              accept="image/png,image/jpeg"
              disabled={uploadingPhoto}
              onChange={(e) => void handlePhotoUpload(e)}
            />
          </div>
        </div>

        <form onSubmit={handleSaveIdentity}>
          <div className="nm-grid nm-grid--3">
            <Input
              id="id-full-name"
              label="Full Name (Required)"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="e.g. Aarav Sharma"
              required
            />
            <Input
              id="id-roll-no"
              label="Roll Number (Required)"
              value={rollNumber}
              onChange={(e) => setRollNumber(e.target.value)}
              placeholder="e.g. 09"
              required
            />
            <Input
              id="id-academic-level"
              label="Academic Level (Required)"
              value={academicLevel}
              onChange={(e) => setAcademicLevel(e.target.value)}
              placeholder="e.g. Secondary / High School"
              required
            />
          </div>
          <div className="nm-grid nm-grid--4" style={{ marginTop: 'var(--space-3)' }}>
            <Input
              id="id-class-name"
              label="Class / Grade (Required)"
              value={className}
              onChange={(e) => setClassName(e.target.value)}
              placeholder="e.g. Grade 9"
              required
            />
            <Input
              id="id-section"
              label="Section"
              value={section}
              onChange={(e) => setSection(e.target.value)}
              placeholder="e.g. A"
            />
            <Input
              id="id-year"
              label="Academic Year (Required)"
              value={academicYear}
              onChange={(e) => setAcademicYear(e.target.value)}
              placeholder="2026-2027"
              required
            />
            <Input
              id="id-inst"
              label="School / College (Required)"
              value={institution}
              onChange={(e) => setInstitution(e.target.value)}
              placeholder="e.g. Classora High School"
              required
            />
          </div>
          <div style={{ marginTop: 'var(--space-3)', maxWidth: '300px' }}>
            <Input
              id="id-adm"
              label="Admission No. (Optional)"
              value={admissionNumber}
              onChange={(e) => setAdmissionNumber(e.target.value)}
              placeholder="e.g. ADM-2026-104"
            />
          </div>
          <div className="nm-actions" style={{ marginTop: 'var(--space-4)' }}>
            <Button type="submit" variant="primary" disabled={saving}>
              {saving ? 'Saving Identity...' : 'Save Verified Student Identity'}
            </Button>
            {profile?.is_identity_complete && (
              <Badge variant="success">Identity Verified</Badge>
            )}
          </div>
        </form>
      </Card>

      {portfolio && (
        <>
          <div className="nm-grid nm-grid--3">
            <Card title="Completed Assignments">
              <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 700 }}>
                {portfolio.academic_progress.completed_assignments}
              </div>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                Pending open assignments: {portfolio.academic_progress.pending_assignments}
              </div>
            </Card>
            <Card title="Approved Practicals">
              <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 700 }}>
                {portfolio.academic_progress.approved_practicals}
              </div>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                Academic year {portfolio.selected_academic_year}
              </div>
            </Card>
            <Card title="Subject-Wise Performance">
              {portfolio.academic_progress.subject_performance.length === 0 ? (
                <div style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-muted)' }}>
                  No approved results yet.
                </div>
              ) : (
                <div style={{ display: 'grid', gap: 'var(--space-1)' }}>
                  {portfolio.academic_progress.subject_performance.map((s) => (
                    <div key={s.subject} style={{ fontSize: 'var(--text-sm)' }}>
                      <strong>{s.subject}:</strong> {s.earned_marks}/{s.max_marks} ({s.percentage}%)
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          <Card
            title="Section B: Assignment History"
            subtitle="Permanent record of your submitted assignments and teacher-approved results."
          >
            {portfolio.assignment_history.length === 0 ? (
              <p style={{ color: 'var(--color-text-muted)', margin: 0 }}>
                No assignment submissions recorded for {portfolio.selected_academic_year}.
              </p>
            ) : (
              <div className="nm-table-wrap">
                <table className="nm-table">
                  <thead>
                    <tr>
                      <th>Assignment</th>
                      <th>Subject</th>
                      <th>Version</th>
                      <th>Status</th>
                      <th>Approved Marks</th>
                      <th>Teacher Feedback</th>
                    </tr>
                  </thead>
                  <tbody>
                    {portfolio.assignment_history.map((item) => (
                      <tr key={item.submission_id}>
                        <td>
                          <strong>{item.assignment_title}</strong>
                          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                            {item.original_filename}
                          </div>
                        </td>
                        <td>{item.subject}</td>
                        <td>
                          v{item.version_number}
                          {item.previous_versions_count > 0 && (
                            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-muted)' }}>
                              {' '}({item.previous_versions_count} prior)
                            </span>
                          )}
                        </td>
                        <td>
                          <Badge variant={item.is_released ? 'success' : 'neutral'}>
                            {item.is_released ? 'Released' : item.evaluation_status}
                          </Badge>
                        </td>
                        <td>
                          {item.is_released && item.teacher_approved_marks !== null
                            ? `${item.teacher_approved_marks} / ${item.max_marks}`
                            : 'Pending Teacher Approval'}
                        </td>
                        <td style={{ maxWidth: '280px', fontSize: 'var(--text-sm)' }}>
                          {item.teacher_feedback || '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card
            title="Section D: Practical Examination Record (Teacher-Approved)"
            subtitle="Only teacher-approved practical examination marks appear in your official portfolio."
          >
            {portfolio.practical_records.length === 0 ? (
              <p style={{ color: 'var(--color-text-muted)', margin: 0 }}>
                No approved practical examination records for {portfolio.selected_academic_year}.
              </p>
            ) : (
              <div className="nm-table-wrap">
                <table className="nm-table">
                  <thead>
                    <tr>
                      <th>Practical Exam</th>
                      <th>Subject</th>
                      <th>Date</th>
                      <th>Marks</th>
                      <th>Teacher Remarks</th>
                    </tr>
                  </thead>
                  <tbody>
                    {portfolio.practical_records.map((p) => (
                      <tr key={p.mark_id}>
                        <td><strong>{p.title}</strong></td>
                        <td>{p.subject}</td>
                        <td>{p.exam_date}</td>
                        <td>
                          <strong>{p.total_marks} / {p.max_marks}</strong>
                        </td>
                        <td>{p.remarks || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
