import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { apiClient } from '../../services/apiClient';
import AuthShell from '../../components/auth/AuthShell';

/**
 * Handles Supabase OAuth PKCE redirects and email confirmation callbacks.
 * Enforces mandatory guardian verification & profile completion for students
 * without forcing already-verified students to repeat onboarding.
 */
export default function AuthCallbackPage(): React.ReactElement {
  const { loading, isAuthenticated, accountType, isPasswordRecovery } = useAuth();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [timedOut, setTimedOut] = useState(false);

  const urlError =
    searchParams.get('error_description') ||
    searchParams.get('error') ||
    null;

  useEffect(() => {
    if (urlError || loading) return;

    if (isPasswordRecovery) {
      navigate('/reset-password', { replace: true });
      return;
    }

    if (isAuthenticated) {
      if (!accountType) {
        navigate('/onboarding', { replace: true });
        return;
      }
      if (accountType === 'teacher') {
        navigate('/teacher', { replace: true });
        return;
      }
      if (accountType === 'guardian') {
        navigate('/guardian', { replace: true });
        return;
      }
      if (accountType === 'administrator') {
        navigate('/admin', { replace: true });
        return;
      }
      // Returning or new Google OAuth student: verify backend guardian status before entering /student
      apiClient
        .getGuardianVerificationStatus()
        .then((gv) => {
          if (!gv.can_complete_onboarding) {
            navigate(
              gv.verification_id ? '/guardian-verification-pending' : '/onboarding',
              { replace: true }
            );
          } else {
            navigate('/student', { replace: true });
          }
        })
        .catch(() => {
          navigate('/onboarding', { replace: true });
        });
      return;
    }

    const timer = window.setTimeout(() => {
      setTimedOut(true);
    }, 5500);
    return () => window.clearTimeout(timer);
  }, [urlError, loading, isAuthenticated, accountType, isPasswordRecovery, navigate]);

  if (urlError) {
    return (
      <AuthShell
        title="Authentication incomplete"
        subtitle="We could not complete the sign-in callback."
      >
        <div className="nm-auth-alert nm-auth-alert--error" role="alert">
          {urlError}
        </div>
        <Link to="/login" style={{ textDecoration: 'none' }}>
          <button type="button" className="nm-auth-btn nm-auth-btn--primary">
            Return to Sign In
          </button>
        </Link>
      </AuthShell>
    );
  }

  if (timedOut && !isAuthenticated) {
    return (
      <AuthShell
        title="Email confirmed or session expired"
        subtitle="Continue by signing in to your Classora account."
      >
        <div className="nm-auth-alert nm-auth-alert--info" role="status">
          If you just verified your email address, your account is ready. Sign in below to enter
          your classroom.
        </div>
        <Link to="/login" style={{ textDecoration: 'none' }}>
          <button type="button" className="nm-auth-btn nm-auth-btn--primary">
            Continue to Sign In
          </button>
        </Link>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      title="Completing sign-in"
      subtitle="Securing your session and preparing your workspace..."
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          gap: '0.75rem',
          padding: '1.25rem 0',
          color: '#cbd5e1',
          fontSize: '0.92rem',
        }}
        role="status"
      >
        <span className="nm-auth-spinner" aria-hidden="true" />
        Verifying credentials with Supabase...
      </div>
    </AuthShell>
  );
}
