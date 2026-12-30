import React, { useState } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import AuthShell, { GoogleIcon } from '../../components/auth/AuthShell';

export default function LoginPage(): React.ReactElement {
  const {
    isConfigured,
    loading,
    isAuthenticated,
    accountType,
    signInWithEmail,
    signInWithGoogle,
  } = useAuth();
  const location = useLocation();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const stateMsg = (location.state as { message?: string } | null)?.message ?? null;

  // Redirect already-authenticated users cleanly without flicker
  if (!loading && isAuthenticated) {
    if (!accountType) {
      return <Navigate to="/onboarding" replace />;
    }
    const target =
      accountType === 'teacher'
        ? '/teacher'
        : accountType === 'guardian'
          ? '/guardian'
          : accountType === 'administrator'
            ? '/admin'
            : '/student';
    return <Navigate to={target} replace />;
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !trimmedEmail.includes('@')) {
      setError('Please enter a valid email address.');
      return;
    }
    if (!password) {
      setError('Please enter your password.');
      return;
    }

    setSubmitting(true);
    const { error: signInErr } = await signInWithEmail(trimmedEmail, password);
    setSubmitting(false);
    if (signInErr) {
      setError(signInErr);
    }
  };

  const handleGoogle = async () => {
    setError(null);
    setGoogleLoading(true);
    const { error: oauthErr } = await signInWithGoogle();
    if (oauthErr) {
      setGoogleLoading(false);
      setError(oauthErr);
    }
  };

  return (
    <AuthShell title="Welcome back" subtitle="Your classroom is waiting.">
      {!isConfigured && (
        <div className="nm-auth-alert nm-auth-alert--error" role="alert">
          Supabase authentication is not configured. Add <code>VITE_SUPABASE_URL</code> and{' '}
          <code>VITE_SUPABASE_PUBLISHABLE_KEY</code> to <code>frontend/.env.local</code>.
        </div>
      )}

      {stateMsg && (
        <div className="nm-auth-alert nm-auth-alert--success" role="status">
          {stateMsg}
        </div>
      )}

      {error && (
        <div className="nm-auth-alert nm-auth-alert--error" role="alert">
          {error}
        </div>
      )}

      <form className="nm-auth-form" onSubmit={(e) => void handleSubmit(e)} noValidate>
        <div className="nm-auth-field">
          <label className="nm-auth-label" htmlFor="login-email">
            Email address
          </label>
          <input
            id="login-email"
            type="email"
            autoComplete="email"
            className="nm-auth-input"
            placeholder="name@school.edu"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            disabled={submitting || googleLoading || !isConfigured}
            required
          />
        </div>

        <div className="nm-auth-field">
          <div className="nm-auth-label-row">
            <label className="nm-auth-label" htmlFor="login-password">
              Password
            </label>
            <Link to="/forgot-password" className="nm-auth-link">
              Forgot password?
            </Link>
          </div>
          <div className="nm-auth-input-wrap">
            <input
              id="login-password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="current-password"
              className="nm-auth-input nm-auth-input--with-toggle"
              placeholder="Enter your password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={submitting || googleLoading || !isConfigured}
              required
            />
            <button
              type="button"
              className="nm-auth-toggle-btn"
              onClick={() => setShowPassword((v) => !v)}
              aria-label={showPassword ? 'Hide password' : 'Show password'}
            >
              {showPassword ? 'Hide' : 'Show'}
            </button>
          </div>
        </div>

        <button
          type="submit"
          className="nm-auth-btn nm-auth-btn--primary"
          disabled={submitting || googleLoading || !isConfigured}
        >
          {submitting ? (
            <>
              <span className="nm-auth-spinner" aria-hidden="true" />
              Signing in...
            </>
          ) : (
            'Sign In'
          )}
        </button>

        <div className="nm-auth-divider">or</div>

        <button
          type="button"
          className="nm-auth-btn nm-auth-btn--google"
          onClick={() => void handleGoogle()}
          disabled={submitting || googleLoading || !isConfigured}
        >
          {googleLoading ? (
            <>
              <span className="nm-auth-spinner" aria-hidden="true" />
              Redirecting to Google...
            </>
          ) : (
            <>
              <GoogleIcon />
              Continue with Google
            </>
          )}
        </button>
      </form>

      <div className="nm-auth-footer">
        New to Classora?{' '}
        <Link to="/register" className="nm-auth-link">
          Create an account
        </Link>
      </div>
    </AuthShell>
  );
}
