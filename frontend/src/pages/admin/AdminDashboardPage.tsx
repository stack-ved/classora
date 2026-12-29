import React, { useCallback, useEffect, useState } from 'react';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card } from '../../components/ui';
import { ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';
import type {
  AdminAIEvaluationHealthResponse,
  AssignmentReminderHistoryResponse,
  SystemInfoResponse,
} from '../../types/api';

type AdminTab =
  | 'overview'
  | 'teachers'
  | 'students'
  | 'classes'
  | 'assignments'
  | 'activity'
  | 'settings';

const TABS: { id: AdminTab; label: string }[] = [
  { id: 'overview', label: 'Overview' },
  { id: 'teachers', label: 'Teachers' },
  { id: 'students', label: 'Students' },
  { id: 'classes', label: 'Classes' },
  { id: 'assignments', label: 'Assignments' },
  { id: 'activity', label: 'System Activity' },
  { id: 'settings', label: 'Settings' },
];

export default function AdminDashboardPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const [activeTab, setActiveTab] = useState<AdminTab>('overview');
  const [sysInfo, setSysInfo] = useState<SystemInfoResponse | null>(null);
  const [aiHealth, setAiHealth] = useState<AdminAIEvaluationHealthResponse | null>(null);
  const [reminders, setReminders] = useState<AssignmentReminderHistoryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAdminData = useCallback(async () => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const [info, health, rem] = await Promise.all([
        apiClient.getSystemInfo(),
        apiClient.getAdminAIEvaluationHealth(actor).catch(() => null),
        apiClient.listAssignmentReminderHistory(actor).catch(() => null),
      ]);
      setSysInfo(info);
      setAiHealth(health);
      setReminders(rem);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Unable to load administrator overview.');
    } finally {
      setLoading(false);
    }
  }, [actor]);

  useEffect(() => {
    void loadAdminData();
  }, [loadAdminData]);

  if (loading && !sysInfo) return <LoadingState message="Loading administrator console..." />;

  const totalCheckingJobs = aiHealth
    ? Object.values(aiHealth.job_counts_by_status).reduce((acc, v) => acc + v, 0)
    : 0;

  return (
    <div style={{ display: 'grid', gap: 'var(--space-6)' }}>
      <div className="nm-page-header">
        <div>
          <h1>Administrator Console</h1>
          <p>Monitor school operations, checking activity, and platform configuration.</p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => void loadAdminData()}>
          Refresh Status
        </Button>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadAdminData()} />}

      <div className="nm-actions" style={{ flexWrap: 'wrap' }} role="tablist" aria-label="Administrator sections">
        {TABS.map((tab) => (
          <Button
            key={tab.id}
            size="sm"
            variant={activeTab === tab.id ? 'primary' : 'secondary'}
            role="tab"
            aria-selected={activeTab === tab.id}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </Button>
        ))}
      </div>

      {activeTab === 'overview' && (
        <>
          <div className="nm-grid nm-grid--3">
            <Card>
              <div className="nm-stat-label">Platform Status</div>
              <div className="nm-stat-value" style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                <Badge variant="success">Operational</Badge>
              </div>
              <p className="nm-muted" style={{ margin: '0.4rem 0 0', fontSize: '0.84rem' }}>
                {sysInfo ? `${sysInfo.application} v${sysInfo.version} (${sysInfo.environment})` : 'Connected'}
              </p>
            </Card>
            <Card>
              <div className="nm-stat-label">Smart Assignment Checking</div>
              <div className="nm-stat-value">{totalCheckingJobs}</div>
              <p className="nm-muted" style={{ margin: '0.4rem 0 0', fontSize: '0.84rem' }}>
                {aiHealth?.enabled ? 'Active — teacher approval required' : 'Standby (feature flag off)'}
              </p>
            </Card>
            <Card>
              <div className="nm-stat-label">Guardian Reminder Emails</div>
              <div className="nm-stat-value">{reminders?.total ?? 0}</div>
              <p className="nm-muted" style={{ margin: '0.4rem 0 0', fontSize: '0.84rem' }}>
                Tracked across published assignments
              </p>
            </Card>
          </div>

          <InfoBanner
            title="Teacher Authority Safeguard Active"
            message="Smart Assignment Checking assists teachers with reading work and diagnosing mistakes, but final marks and feedback are published only after explicit teacher approval."
          />
        </>
      )}

      {activeTab === 'activity' && (
        <Card
          title="System Activity & Guardian Reminder Log"
          subtitle="Recent automatic reminder activity across all classrooms (guardian emails are masked)."
        >
          {!reminders || reminders.items.length === 0 ? (
            <p className="nm-muted" style={{ margin: 0 }}>
              No reminder activity recorded yet. Activity appears automatically once teachers publish assignments with deadlines.
            </p>
          ) : (
            <div className="nm-table-wrap">
              <table className="nm-table">
                <thead>
                  <tr>
                    <th>Student</th>
                    <th>Assignment</th>
                    <th>Guardian Email</th>
                    <th>Type</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {reminders.items.slice(0, 20).map((item) => (
                    <tr key={item.reminder_id}>
                      <td><strong>{item.student_name}</strong></td>
                      <td>{item.assignment_title}</td>
                      <td><code>{item.masked_guardian_email || '—'}</code></td>
                      <td>{item.reminder_type === 'before_deadline' ? 'Before Deadline' : 'Overdue'}</td>
                      <td><Badge variant={item.status === 'sent' ? 'success' : 'neutral'} size="sm">{item.status}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {activeTab === 'settings' && (
        <Card title="Platform Settings" subtitle="Safe configuration summary (credentials are never shown in the browser).">
          <div style={{ display: 'grid', gap: '0.6rem', fontSize: '0.9rem' }}>
            <div><strong>Environment:</strong> {sysInfo?.environment ?? '—'}</div>
            <div><strong>Smart Assignment Checking:</strong> {aiHealth?.enabled ? 'Enabled' : 'Disabled (ENABLE_AI_EVALUATION_ENGINE=false)'}</div>
            <div><strong>AI Document Reading Connected:</strong> {aiHealth?.gemini_configured ? 'Yes' : 'Not configured'}</div>
            <div><strong>Guardian Email Verification:</strong> Active (EmailJS server-side)</div>
          </div>
        </Card>
      )}

      {(activeTab === 'teachers' || activeTab === 'students' || activeTab === 'classes' || activeTab === 'assignments') && (
        <Card
          title={`${TABS.find((t) => t.id === activeTab)?.label} Directory`}
          subtitle="Role-protected school records managed through verified Classora accounts."
        >
          <p className="nm-muted" style={{ margin: 0 }}>
            Teachers manage their own classrooms, rosters, and assignments directly from the Teacher Workspace. Administrator directory actions respect server-side role permissions and audit logging.
          </p>
        </Card>
      )}
    </div>
  );
}
