import React, { useState } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useAuth } from '../../context/AuthContext';
import AuthShell, { GoogleIcon } from '../../components/auth/AuthShell';

export default function LoginPage(): React.ReactElement {
  const { t } = useTranslation();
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
      setError(t('auth.errInvalidEmail'));
      return;
    }
    if (!password) {
      setError(t('auth.errPasswordRequired'));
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
    <AuthShell title={t('auth.welcomeBack')} subtitle={t('auth.classroomWaiting')}>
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
            {t('auth.email')}
          </label>
          <input
            id="login-email"
            type="email"
            autoComplete="email"
            className="nm-auth-input"
            placeholder={t('auth.emailPlaceholder')}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            disabled={submitting || googleLoading || !isConfigured}
            required
          />
        </div>

        <div className="nm-auth-field">
          <div className="nm-auth-label-row">
            <label className="nm-auth-label" htmlFor="login-password">
              {t('auth.password')}
            </label>
            <Link to="/forgot-password" className="nm-auth-link">
              {t('auth.forgotPassword')}
            </Link>
          </div>
          <div className="nm-auth-input-wrap">
            <input
              id="login-password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="current-password"
              className="nm-auth-input nm-auth-input--with-toggle"
              placeholder={t('auth.passwordPlaceholder')}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={submitting || googleLoading || !isConfigured}
              required
            />
            <button
              type="button"
              className="nm-auth-toggle-btn"
              onClick={() => setShowPassword((v) => !v)}
              aria-label={showPassword ? t('common.hide') : t('common.show')}
            >
              {showPassword ? t('common.hide') : t('common.show')}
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
              {t('auth.signingIn')}
            </>
          ) : (
            t('common.signIn')
          )}
        </button>

        <div className="nm-auth-divider">{t('common.or')}</div>

        <button
          type="button"
          className="nm-auth-btn nm-auth-btn--google"
          onClick={() => void handleGoogle()}
          disabled={submitting || googleLoading || !isConfigured}
        >
          {googleLoading ? (
            <>
              <span className="nm-auth-spinner" aria-hidden="true" />
              {t('auth.redirectingGoogle')}
            </>
          ) : (
            <>
              <GoogleIcon />
              {t('auth.continueWithGoogle')}
            </>
          )}
        </button>
      </form>

      <div className="nm-auth-footer">
        {t('auth.newToClassora')}{' '}
        <Link to="/register" className="nm-auth-link">
          {t('auth.createAccountBtn')}
        </Link>
      </div>
    </AuthShell>
  );
}
