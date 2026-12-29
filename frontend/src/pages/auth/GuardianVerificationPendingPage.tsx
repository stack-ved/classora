import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import AuthShell from '../../components/auth/AuthShell';
import { useAuth } from '../../context/AuthContext';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import type { GuardianVerificationStatusResponse } from '../../types/api';

export default function GuardianVerificationPendingPage(): React.ReactElement {
  const { user, fullName, signOut } = useAuth();
  const { actor } = useDemoAuth();
  const navigate = useNavigate();

  const [statusData, setStatusData] = useState<GuardianVerificationStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [showChangeForm, setShowChangeForm] = useState(false);
  const [newGuardianName, setNewGuardianName] = useState('');
  const [newGuardianEmail, setNewGuardianEmail] = useState('');

  const refreshStatus = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      let data = await apiClient.getGuardianVerificationStatus(actor);
      // If student just confirmed Supabase email and had pending guardian details in sessionStorage, initiate now
      if (!data.verification_id) {
        const rawPending = sessionStorage.getItem('classora_pending_guardian');
        if (rawPending) {
          const parsed = JSON.parse(rawPending) as {
            student_name: string;
            guardian_name: string;
            guardian_email: string;
          };
          const initRes = await apiClient.initiateGuardianVerification(
            {
              student_name: parsed.student_name,
              guardian_name: parsed.guardian_name,
              guardian_email: parsed.guardian_email,
            },
            actor
          );
          sessionStorage.removeItem('classora_pending_guardian');
          setNotice(initRes.delivery_message);
          data = await apiClient.getGuardianVerificationStatus(actor);
        } else if (user?.user_metadata?.pending_guardian_email) {
          const initRes = await apiClient.initiateGuardianVerification(
            {
              student_name: fullName || 'Student',
              guardian_name: String(user.user_metadata.pending_guardian_name || 'Guardian'),
              guardian_email: String(user.user_metadata.pending_guardian_email),
            },
            actor
          );
          setNotice(initRes.delivery_message);
          data = await apiClient.getGuardianVerificationStatus(actor);
        }
      }
      setStatusData(data);
      if (data.status === 'guardian_verified') {
        navigate('/student/portfolio', { replace: true });
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : 'Unable to fetch guardian verification status.'
      );
    } finally {
      setLoading(false);
    }
  }, [actor, fullName, navigate, user]);

  useEffect(() => {
    void refreshStatus();
  }, [refreshStatus]);

  const handleResend = async () => {
    setActionLoading(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiClient.resendGuardianVerification(actor);
      setNotice(res.delivery_message);
      await refreshStatus();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : 'Unable to resend verification email.'
      );
    } finally {
      setActionLoading(false);
    }
  };

  const handleChangeEmail = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionLoading(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiClient.changeGuardianEmail(
        {
          guardian_name: newGuardianName.trim(),
          guardian_email: newGuardianEmail.trim().toLowerCase(),
        },
        actor
      );
      setNotice(res.delivery_message);
      setShowChangeForm(false);
      setNewGuardianName('');
      setNewGuardianEmail('');
      await refreshStatus();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : 'Unable to update guardian email.'
      );
    } finally {
      setActionLoading(false);
    }
  };

  return (
    <AuthShell
      title="Guardian Verification Required"
      subtitle="Your guardian must verify their email address before your Classora student onboarding can be completed."
      wide
    >
      {error && (
        <div className="nm-auth-alert nm-auth-alert--error" role="alert">
          {error}
        </div>
      )}
      {notice && (
        <div className="nm-auth-alert nm-auth-alert--success" role="status">
          {notice}
        </div>
      )}

      {loading ? (
        <p style={{ color: '#94a3b8', fontSize: '0.9rem' }}>Checking verification status...</p>
      ) : (
        <div style={{ display: 'grid', gap: '1rem' }}>
          <div
            style={{
              padding: '1rem',
              borderRadius: '12px',
              background: 'rgba(255, 255, 255, 0.05)',
              border: '1px solid rgba(148, 163, 184, 0.25)',
              fontSize: '0.9rem',
              color: '#e2e8f0',
              lineHeight: 1.6,
            }}
          >
            <div>
              <strong>Status:</strong>{' '}
              <code>{statusData?.status ?? 'pending_guardian_verification'}</code>
            </div>
            {statusData?.masked_guardian_email && (
              <div>
                <strong>Guardian Email:</strong> {statusData.masked_guardian_email}
              </div>
            )}
            <p style={{ margin: '0.6rem 0 0', color: '#94a3b8', fontSize: '0.84rem' }}>
              Ask your guardian to check their inbox (and spam folder) and click the single-use
              verification link. Links remain valid for 24 hours.
            </p>
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem' }}>
            <button
              type="button"
              className="nm-auth-btn nm-auth-btn--primary"
              disabled={actionLoading}
              onClick={() => void refreshStatus()}
            >
              Refresh Verification Status
            </button>
            <button
              type="button"
              className="nm-auth-btn nm-auth-btn--secondary"
              disabled={actionLoading}
              onClick={() => void handleResend()}
            >
              {actionLoading ? 'Sending...' : 'Resend Verification Email'}
            </button>
            <button
              type="button"
              className="nm-auth-btn nm-auth-btn--secondary"
              onClick={() => setShowChangeForm((v) => !v)}
            >
              {showChangeForm ? 'Cancel Email Change' : 'Change Guardian Email'}
            </button>
          </div>

          {showChangeForm && (
            <form
              className="nm-auth-form"
              onSubmit={(e) => void handleChangeEmail(e)}
              style={{ marginTop: '0.5rem' }}
            >
              <div className="nm-auth-field">
                <label className="nm-auth-label" htmlFor="chg-g-name">
                  New guardian full name
                </label>
                <input
                  id="chg-g-name"
                  type="text"
                  className="nm-auth-input"
                  value={newGuardianName}
                  onChange={(e) => setNewGuardianName(e.target.value)}
                  required
                />
              </div>
              <div className="nm-auth-field">
                <label className="nm-auth-label" htmlFor="chg-g-email">
                  New guardian email address
                </label>
                <input
                  id="chg-g-email"
                  type="email"
                  className="nm-auth-input"
                  value={newGuardianEmail}
                  onChange={(e) => setNewGuardianEmail(e.target.value)}
                  required
                />
              </div>
              <button
                type="submit"
                className="nm-auth-btn nm-auth-btn--primary"
                disabled={actionLoading}
              >
                Send Verification Link to New Address
              </button>
            </form>
          )}

          <button
            type="button"
            className="nm-auth-btn nm-auth-btn--secondary"
            onClick={() => void signOut()}
          >
            Sign Out
          </button>
        </div>
      )}
    </AuthShell>
  );
}
