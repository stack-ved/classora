import React, { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import AuthShell from '../../components/auth/AuthShell';
import { apiClient, ApiError } from '../../services/apiClient';
import type { GuardianVerificationConfirmResponse } from '../../types/api';

// Deduplicate single-use token confirmation across React StrictMode double-mounts
const confirmRequestCache = new Map<string, Promise<GuardianVerificationConfirmResponse>>();

function confirmTokenOnce(
  token: string,
  studentId: string | null
): Promise<GuardianVerificationConfirmResponse> {
  const key = `${token}::${studentId ?? ''}`;
  const existing = confirmRequestCache.get(key);
  if (existing) return existing;
  const promise = apiClient.confirmGuardianVerification({
    token,
    student_user_id: studentId,
  });
  confirmRequestCache.set(key, promise);
  return promise;
}

export default function VerifyGuardianEmailPage(): React.ReactElement {
  const [searchParams] = useSearchParams();
  const token = searchParams.get('token') || '';
  const studentId = searchParams.get('student') || null;

  const [state, setState] = useState<'verifying' | 'success' | 'error'>('verifying');
  const [result, setResult] = useState<GuardianVerificationConfirmResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string>('');

  useEffect(() => {
    if (!token || token.trim().length < 16) {
      setState('error');
      setErrorMessage('The verification link is missing or incomplete.');
      return;
    }
    let cancelled = false;
    confirmTokenOnce(token.trim(), studentId)
      .then((res) => {
        if (cancelled) return;
        setResult(res);
        setState('success');
      })
      .catch((err) => {
        if (cancelled) return;
        setState('error');
        setErrorMessage(
          err instanceof ApiError
            ? err.detail
            : 'Verification failed. The link may be expired, invalid, or already used.'
        );
      });
    return () => {
      cancelled = true;
    };
  }, [token, studentId]);

  if (state === 'verifying') {
    return (
      <AuthShell
        title="Verifying Guardian Email"
        subtitle="Please wait while Classora validates your single-use verification link."
      >
        <p style={{ color: '#94a3b8', fontSize: '0.92rem' }}>
          Validating verification token with the server...
        </p>
      </AuthShell>
    );
  }

  if (state === 'success' && result) {
    return (
      <AuthShell
        title="Guardian Email Verified"
        subtitle="Thank you for confirming your email address."
      >
        <div className="nm-auth-alert nm-auth-alert--success" role="status">
          <strong>{result.guardian_name}</strong> ({result.masked_guardian_email}) has been
          verified. Student onboarding on Classora can now continue.
        </div>
        <p style={{ fontSize: '0.85rem', color: '#94a3b8', lineHeight: 1.55, margin: '0 0 1.25rem' }}>
          Note: Email verification confirms control of this email address for future teacher-approved
          progress reports.
        </p>
        <Link to="/student/portfolio" style={{ textDecoration: 'none' }}>
          <button type="button" className="nm-auth-btn nm-auth-btn--primary">
            Continue Student Onboarding
          </button>
        </Link>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      title="Verification Link Expired or Invalid"
      subtitle="We could not verify this guardian email link."
    >
      <div className="nm-auth-alert nm-auth-alert--error" role="alert">
        {errorMessage}
      </div>
      <p style={{ fontSize: '0.85rem', color: '#94a3b8', lineHeight: 1.55, margin: '0 0 1.25rem' }}>
        Verification links are single-use and expire after 24 hours. Sign in to the student account
        to request a fresh verification email.
      </p>
      <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
        <Link to="/guardian-verification-pending" style={{ textDecoration: 'none' }}>
          <button type="button" className="nm-auth-btn nm-auth-btn--primary">
            Resend Verification Email
          </button>
        </Link>
        <Link to="/login" style={{ textDecoration: 'none' }}>
          <button type="button" className="nm-auth-btn nm-auth-btn--secondary">
            Return to Sign In
          </button>
        </Link>
      </div>
    </AuthShell>
  );
}
