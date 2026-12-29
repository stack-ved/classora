import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card, Input } from '../../components/ui';
import { ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';
import type {
  AcademicReportSummary,
  GuardianLinkResponse,
  ReportShareResponse,
  StudentPortfolioResponse,
} from '../../types/api';

export default function TeacherStudentPortfolioPage(): React.ReactElement {
  const { profileId } = useParams<{ profileId: string }>();
  const { actor } = useDemoAuth();

  const [portfolio, setPortfolio] = useState<StudentPortfolioResponse | null>(null);
  const [selectedYear, setSelectedYear] = useState('');
  const [guardians, setGuardians] = useState<GuardianLinkResponse[]>([]);
  const [reports, setReports] = useState<AcademicReportSummary[]>([]);
  const [latestShare, setLatestShare] = useState<ReportShareResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Guardian link form
  const [guardianName, setGuardianName] = useState('');
  const [guardianEmail, setGuardianEmail] = useState('');
  const [relationship, setRelationship] = useState('Parent / Guardian');

  // Report generation form
  const [teacherRemarks, setTeacherRemarks] = useState('');
  const [selectedGuardianLinkId, setSelectedGuardianLinkId] = useState('');

  const loadAll = async (year?: string) => {
    if (!actor || !profileId) return;
    setLoading(true);
    setError(null);
    try {
      const [port, grds, reps] = await Promise.all([
        apiClient.getTeacherStudentPortfolio(actor, profileId, year || undefined),
        apiClient.listGuardians(actor, profileId),
        apiClient.listStudentReports(actor, profileId),
      ]);
      setPortfolio(port);
      setSelectedYear(port.selected_academic_year);
      setGuardians(grds.items);
      if (grds.items[0] && !selectedGuardianLinkId) {
        setSelectedGuardianLinkId(grds.items[0].link_id);
      }
      setReports(reps.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load student portfolio.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAll();
  }, [actor, profileId]);

  const handleLinkGuardian = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor || !profileId) return;
    setError(null);
    setNotice(null);
    try {
      const created = await apiClient.linkGuardian(actor, profileId, {
        guardian_name: guardianName.trim(),
        guardian_email: guardianEmail.trim(),
        relationship: relationship.trim() || 'Guardian',
      });
      setGuardians((prev) => [...prev, created]);
      setSelectedGuardianLinkId(created.link_id);
      setGuardianName('');
      setGuardianEmail('');
      setNotice(`Authorized guardian ${created.guardian_name} linked.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to link guardian.');
    }
  };

  const handleGenerateReport = async () => {
    if (!actor || !profileId) return;
    setError(null);
    setNotice(null);
    try {
      await apiClient.generateStudentReport(actor, profileId, {
        academic_year: selectedYear || undefined,
        teacher_remarks: teacherRemarks.trim(),
      });
      setNotice('Progress report generated and saved to student record.');
      await loadAll(selectedYear);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to generate progress report.');
    }
  };

  const handleDownloadPdf = async (reportId: string) => {
    if (!actor) return;
    setError(null);
    try {
      const blob = await apiClient.downloadReportPdfBlob(actor, reportId);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `classora_report_${reportId}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to download PDF report.');
    }
  };

  const handleShareReport = async (reportId: string) => {
    if (!actor || !selectedGuardianLinkId) {
      setError('Link and select an authorized guardian before sharing.');
      return;
    }
    setError(null);
    setNotice(null);
    try {
      const share = await apiClient.createReportShare(actor, reportId, {
        guardian_link_id: selectedGuardianLinkId,
        expires_in_days: 7,
      });
      setLatestShare(share);
      setNotice(
        `Time-limited revocable share created for ${share.guardian_name} (${share.guardian_email}).`
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to share report.');
    }
  };

  const handleRevokeShare = async (shareId: string) => {
    if (!actor) return;
    try {
      await apiClient.revokeReportShare(actor, shareId);
      setLatestShare(null);
      setNotice('Guardian share revoked immediately.');
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to revoke share.');
    }
  };

  const handleDownloadIndividualReport = async () => {
    if (!actor || !profileId) return;
    setError(null);
    try {
      const blob = await apiClient.downloadIndividualStudentReportPdf(
        actor,
        profileId,
        selectedYear || undefined
      );
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `classora_student_report_${portfolio?.identity.student_code || profileId}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to download student PDF report.');
    }
  };

  if (loading && !portfolio) {
    return <LoadingState message="Loading student digital portfolio..." />;
  }

  return (
    <div style={{ display: 'grid', gap: 'var(--space-6)' }}>
      <div className="nm-page-header">
        <div>
          <h1>Student Portfolio &amp; Guardian Reporting</h1>
          <p>
            {portfolio?.identity.full_name} • Roll No. {portfolio?.identity.roll_number || 'Unset'}{' '}
            • {portfolio?.identity.class_name || 'Class unset'} • {portfolio?.identity.student_code}
          </p>
        </div>
        {portfolio && (
          <div className="nm-actions" style={{ alignItems: 'flex-end' }}>
            <Button variant="primary" size="sm" onClick={() => void handleDownloadIndividualReport()}>
              Download Student Report
            </Button>
            <div style={{ minWidth: '180px' }}>
              <label className="nm-input__label" htmlFor="t-port-year">
                Academic Year
              </label>
              <select
                id="t-port-year"
                className="nm-select"
                value={selectedYear}
                onChange={(e) => {
                  setSelectedYear(e.target.value);
                  void loadAll(e.target.value);
                }}
              >
                {portfolio.available_academic_years.map((yr) => (
                  <option key={yr} value={yr}>
                    {yr}
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}
      </div>

      {error && <ErrorBanner message={error} />}
      {notice && <InfoBanner title="Action Complete" message={notice} />}

      {portfolio && (
        <>
          <Card title="Assignment History (AI Suggestions Separated From Teacher-Approved Marks)">
            {portfolio.assignment_history.length === 0 ? (
              <p style={{ color: 'var(--color-text-muted)', margin: 0 }}>
                No assignment submissions in {portfolio.selected_academic_year}.
              </p>
            ) : (
              <div className="nm-table-wrap">
                <table className="nm-table">
                  <thead>
                    <tr>
                      <th>Assignment</th>
                      <th>Subject</th>
                      <th>Version</th>
                      <th>AI Suggested</th>
                      <th>Teacher Approved</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {portfolio.assignment_history.map((a) => (
                      <tr key={a.submission_id}>
                        <td><strong>{a.assignment_title}</strong></td>
                        <td>{a.subject}</td>
                        <td>v{a.version_number}</td>
                        <td>
                          {a.suggested_ai_marks !== null
                            ? `${a.suggested_ai_marks} / ${a.max_marks}`
                            : '—'}
                        </td>
                        <td>
                          <strong>
                            {a.teacher_approved_marks !== null
                              ? `${a.teacher_approved_marks} / ${a.max_marks}`
                              : 'Pending'}
                          </strong>
                        </td>
                        <td>
                          <Badge variant={a.is_released ? 'success' : 'warning'}>
                            {a.evaluation_status}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card title="Practical Examination Record">
            {portfolio.practical_records.length === 0 ? (
              <p style={{ color: 'var(--color-text-muted)', margin: 0 }}>
                No practical examination records for {portfolio.selected_academic_year}.
              </p>
            ) : (
              <div className="nm-table-wrap">
                <table className="nm-table">
                  <thead>
                    <tr>
                      <th>Practical</th>
                      <th>Date</th>
                      <th>Marks</th>
                      <th>Status</th>
                      <th>Remarks</th>
                    </tr>
                  </thead>
                  <tbody>
                    {portfolio.practical_records.map((p) => (
                      <tr key={p.mark_id}>
                        <td><strong>{p.title}</strong></td>
                        <td>{p.exam_date}</td>
                        <td>
                          {p.total_marks !== null ? `${p.total_marks} / ${p.max_marks}` : 'Incomplete'}
                        </td>
                        <td>
                          <Badge variant={p.status === 'approved' ? 'success' : 'warning'}>
                            {p.status}
                          </Badge>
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

      <div className="nm-grid nm-grid--2">
        <Card
          title="Authorized Guardian Links"
          subtitle="Reports may only be shared with explicitly linked, verified guardians."
        >
          <form onSubmit={handleLinkGuardian} style={{ display: 'grid', gap: 'var(--space-3)' }}>
            <Input
              id="grd-name"
              label="Guardian Full Name"
              value={guardianName}
              onChange={(e) => setGuardianName(e.target.value)}
              placeholder="e.g. Sita Adhikari"
              required
            />
            <Input
              id="grd-email"
              label="Guardian Email"
              type="email"
              value={guardianEmail}
              onChange={(e) => setGuardianEmail(e.target.value)}
              placeholder="guardian@example.com"
              required
            />
            <Input
              id="grd-rel"
              label="Relationship"
              value={relationship}
              onChange={(e) => setRelationship(e.target.value)}
              placeholder="Mother / Father / Guardian"
            />
            <Button type="submit" variant="secondary" size="sm">
              Link Authorized Guardian
            </Button>
          </form>

          {guardians.length > 0 && (
            <div style={{ marginTop: 'var(--space-4)', display: 'grid', gap: 'var(--space-2)' }}>
              {guardians.map((g) => (
                <div
                  key={g.link_id}
                  style={{
                    padding: 'var(--space-2) var(--space-3)',
                    borderRadius: 'var(--radius-md)',
                    border: '1px solid var(--color-border)',
                    fontSize: 'var(--text-sm)',
                  }}
                >
                  <strong>{g.guardian_name}</strong> ({g.relationship}) — {g.guardian_email}
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card
          title="Generate & Share Guardian Progress Report"
          subtitle="Produces a downloadable A4 PDF and revocable time-limited guardian share."
        >
          <div className="nm-input-group">
            <label className="nm-input__label" htmlFor="rep-remarks">
              Overall Teacher Remarks
            </label>
            <textarea
              id="rep-remarks"
              className="nm-textarea"
              rows={3}
              value={teacherRemarks}
              onChange={(e) => setTeacherRemarks(e.target.value)}
              placeholder="Summarize strengths, areas for improvement, and next steps..."
            />
          </div>
          <div className="nm-actions" style={{ marginBottom: 'var(--space-4)' }}>
            <Button variant="primary" onClick={() => void handleGenerateReport()}>
              Generate Progress Report
            </Button>
          </div>

          {guardians.length > 0 && (
            <div className="nm-input-group">
              <label className="nm-input__label" htmlFor="share-grd-select">
                Recipient Guardian for Controlled Sharing
              </label>
              <select
                id="share-grd-select"
                className="nm-select"
                value={selectedGuardianLinkId}
                onChange={(e) => setSelectedGuardianLinkId(e.target.value)}
              >
                {guardians.map((g) => (
                  <option key={g.link_id} value={g.link_id}>
                    {g.guardian_name} ({g.guardian_email})
                  </option>
                ))}
              </select>
            </div>
          )}

          {latestShare && (
            <div
              style={{
                padding: 'var(--space-3)',
                borderRadius: 'var(--radius-md)',
                background: 'var(--color-warning-bg)',
                marginBottom: 'var(--space-3)',
                fontSize: 'var(--text-xs)',
              }}
            >
              <strong>Controlled Share Active (Expires {latestShare.expires_at.slice(0, 10)}):</strong>
              <div>Token: <code>{latestShare.share_token}</code></div>
              <div>Requires verified email: <strong>{latestShare.guardian_email}</strong></div>
              <Button
                size="sm"
                variant="secondary"
                style={{ marginTop: '6px' }}
                onClick={() => void handleRevokeShare(latestShare.share_id)}
              >
                Revoke Share Now
              </Button>
            </div>
          )}

          {reports.length > 0 && (
            <div style={{ display: 'grid', gap: 'var(--space-2)' }}>
              {reports.map((r) => (
                <div
                  key={r.report_id}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: 'var(--space-2)',
                    padding: 'var(--space-2) var(--space-3)',
                    borderRadius: 'var(--radius-md)',
                    border: '1px solid var(--color-border)',
                  }}
                >
                  <div style={{ fontSize: 'var(--text-xs)' }}>
                    <strong>{r.academic_year}</strong> • {r.created_at.slice(0, 10)}
                  </div>
                  <div style={{ display: 'flex', gap: 'var(--space-2)' }}>
                    <Button size="sm" variant="secondary" onClick={() => void handleDownloadPdf(r.report_id)}>
                      Download PDF
                    </Button>
                    <Button
                      size="sm"
                      variant="primary"
                      disabled={guardians.length === 0}
                      onClick={() => void handleShareReport(r.report_id)}
                    >
                      Share with Guardian
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
