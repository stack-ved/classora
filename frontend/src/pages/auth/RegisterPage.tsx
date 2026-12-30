import React, { useState } from 'react';
import { Link, Navigate } from 'react-router-dom';
import { useAuth, type AccountType } from '../../context/AuthContext';
import AuthShell, { GoogleIcon } from '../../components/auth/AuthShell';

export default function RegisterPage(): React.ReactElement {
  const {
    isConfigured,
    loading,
    isAuthenticated,
    accountType: existingAccountType,
    signUpWithEmail,
    signInWithGoogle,
  } = useAuth();

  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [guardianName, setGuardianName] = useState('');
  const [guardianEmail, setGuardianEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [accountType, setAccountType] = useState<AccountType>('student');
  const [acceptedTerms, setAcceptedTerms] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmationEmail, setConfirmationEmail] = useState<string | null>(null);
  const [pendingGuardianRedirect, setPendingGuardianRedirect] = useState(false);

  if (pendingGuardianRedirect) {
    return <Navigate to="/guardian-verification-pending" replace />;
  }

  if (!loading && isAuthenticated) {
    if (!existingAccountType) {
      return <Navigate to="/onboarding" replace />;
    }
    return (
      <Navigate
        to={
          existingAccountType === 'teacher'
            ? '/teacher'
            : existingAccountType === 'guardian'
              ? '/guardian'
              : existingAccountType === 'administrator'
                ? '/admin'
                : '/student'
        }
        replace
      />
    );
  }

  const EMAIL_REGEX = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (fullName.trim().length < 2) {
      setError('Please enter your full name.');
      return;
    }
    const trimmedEmail = email.trim();
    if (!trimmedEmail || !EMAIL_REGEX.test(trimmedEmail)) {
      setError('Please enter a valid email address.');
      return;
    }
    if (accountType === 'student') {
      if (guardianName.trim().length < 2) {
        setError("Please enter your guardian's full name.");
        return;
      }
      const trimmedGuardianEmail = guardianEmail.trim();
      if (!trimmedGuardianEmail || !EMAIL_REGEX.test(trimmedGuardianEmail)) {
        setError("Please enter a valid guardian email address.");
        return;
      }
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters long.');
      return;
    }
    if (password !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }
    if (!acceptedTerms) {
      setError('Please acknowledge the academic integrity and platform terms to continue.');
      return;
    }

    setSubmitting(true);
    const outcome = await signUpWithEmail({
      fullName: fullName.trim(),
      email: trimmedEmail,
      password,
      accountType,
      guardianName: accountType === 'student' ? guardianName.trim() : undefined,
      guardianEmail: accountType === 'student' ? guardianEmail.trim().toLowerCase() : undefined,
    });
    setSubmitting(false);

    if (outcome.error) {
      setError(outcome.error);
      return;
    }
    if (outcome.needsEmailConfirmation) {
      setConfirmationEmail(trimmedEmail);
      return;
    }
    if (outcome.needsGuardianVerification) {
      setPendingGuardianRedirect(true);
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

  if (confirmationEmail) {
    return (
      <AuthShell
        title="Verify your email"
        subtitle="One quick step before entering your classroom."
      >
        <div className="nm-auth-alert nm-auth-alert--success" role="status">
          We sent a verification link to <strong>{confirmationEmail}</strong>. Open the link in
          your inbox to confirm your account and sign in.
        </div>
        <p style={{ fontSize: '0.86rem', color: '#94a3b8', lineHeight: 1.55, margin: '0 0 1.25rem' }}>
          Didn&apos;t receive the message? Check your spam folder, or return to the sign-in screen
          once confirmed.
        </p>
        <Link to="/login" style={{ textDecoration: 'none' }}>
          <button type="button" className="nm-auth-btn nm-auth-btn--primary">
            Return to Sign In
          </button>
        </Link>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      title="Create your account"
      subtitle="Join Classora — a smarter way to teach, a better way to learn."
      wide
    >
      {!isConfigured && (
        <div className="nm-auth-alert nm-auth-alert--error" role="alert">
          Supabase authentication is not configured. Add <code>VITE_SUPABASE_URL</code> and{' '}
          <code>VITE_SUPABASE_PUBLISHABLE_KEY</code> to <code>frontend/.env.local</code>.
        </div>
      )}

      {error && (
        <div className="nm-auth-alert nm-auth-alert--error" role="alert">
          {error}
        </div>
      )}

      <form className="nm-auth-form" onSubmit={(e) => void handleSubmit(e)} noValidate>
        <div className="nm-auth-field">
          <label className="nm-auth-label" htmlFor="reg-fullname">
            Full name
          </label>
          <input
            id="reg-fullname"
            type="text"
            autoComplete="name"
            className="nm-auth-input"
            placeholder="e.g. Aarav Sharma"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            disabled={submitting || googleLoading || !isConfigured}
            required
          />
        </div>

        <div className="nm-auth-field">
          <label className="nm-auth-label" htmlFor="reg-email">
            Email address
          </label>
          <input
            id="reg-email"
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
          <span className="nm-auth-label">Account type</span>
          <div className="nm-auth-role-grid" role="radiogroup" aria-label="Select account type">
            <button
              type="button"
              role="radio"
              aria-checked={accountType === 'student'}
              className={`nm-auth-role-card ${accountType === 'student' ? 'nm-auth-role-card--active' : ''}`}
              onClick={() => setAccountType('student')}
              disabled={submitting || googleLoading}
            >
              <span className="nm-auth-role-card__title">Student</span>
              <span className="nm-auth-role-card__desc">
                Join classrooms, submit math work, and review teacher feedback.
              </span>
            </button>

            <button
              type="button"
              role="radio"
              aria-checked={accountType === 'teacher'}
              className={`nm-auth-role-card ${accountType === 'teacher' ? 'nm-auth-role-card--active' : ''}`}
              onClick={() => setAccountType('teacher')}
              disabled={submitting || googleLoading}
            >
              <span className="nm-auth-role-card__title">Teacher</span>
              <span className="nm-auth-role-card__desc">
                Create assignments, verify AI steps, and publish approved grades.
              </span>
            </button>

            <button
              type="button"
              role="radio"
              aria-checked={accountType === 'guardian'}
              className={`nm-auth-role-card ${accountType === 'guardian' ? 'nm-auth-role-card--active' : ''}`}
              onClick={() => setAccountType('guardian')}
              disabled={submitting || googleLoading}
              style={{ gridColumn: '1 / -1' }}
            >
              <span className="nm-auth-role-card__title">Parent / Guardian</span>
              <span className="nm-auth-role-card__desc">
                Request school-verified linking to monitor your child&apos;s assignments and published teacher feedback.
              </span>
            </button>
          </div>
        </div>

        {accountType === 'student' && (
          <div
            style={{
              padding: '0.9rem 1rem',
              borderRadius: '12px',
              background: 'rgba(15, 82, 186, 0.08)',
              border: '1px solid rgba(96, 165, 250, 0.25)',
              display: 'grid',
              gap: '0.75rem',
            }}
          >
            <p style={{ margin: 0, fontSize: '0.84rem', color: '#cbd5e1', lineHeight: 1.5 }}>
              Your guardian&apos;s email address is required. We will send a verification link to
              confirm the address before completing your registration.
            </p>
            <div className="nm-auth-field" style={{ marginBottom: 0 }}>
              <label className="nm-auth-label" htmlFor="reg-guardian-name">
                Guardian full name *
              </label>
              <input
                id="reg-guardian-name"
                type="text"
                className="nm-auth-input"
                placeholder="e.g. Sita Sharma"
                value={guardianName}
                onChange={(e) => setGuardianName(e.target.value)}
                disabled={submitting || googleLoading || !isConfigured}
                required
              />
            </div>
            <div className="nm-auth-field" style={{ marginBottom: 0 }}>
              <label className="nm-auth-label" htmlFor="reg-guardian-email">
                Guardian email address *
              </label>
              <input
                id="reg-guardian-email"
                type="email"
                className="nm-auth-input"
                placeholder="guardian@example.com"
                value={guardianEmail}
                onChange={(e) => setGuardianEmail(e.target.value)}
                disabled={submitting || googleLoading || !isConfigured}
                required
              />
            </div>
          </div>
        )}

        <div className="nm-auth-field">
          <label className="nm-auth-label" htmlFor="reg-password">
            Password
          </label>
          <div className="nm-auth-input-wrap">
            <input
              id="reg-password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="new-password"
              className="nm-auth-input nm-auth-input--with-toggle"
              placeholder="At least 8 characters"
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

        <div className="nm-auth-field">
          <label className="nm-auth-label" htmlFor="reg-confirm">
            Confirm password
          </label>
          <input
            id="reg-confirm"
            type={showPassword ? 'text' : 'password'}
            autoComplete="new-password"
            className="nm-auth-input"
            placeholder="Re-enter your password"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            disabled={submitting || googleLoading || !isConfigured}
            required
          />
        </div>

        <label className="nm-auth-check">
          <input
            type="checkbox"
            checked={acceptedTerms}
            onChange={(e) => setAcceptedTerms(e.target.checked)}
            disabled={submitting || googleLoading}
          />
          <span>
            I acknowledge Classora&apos;s academic integrity guidelines and understand that
            teachers review and approve all final marks.
          </span>
        </label>

        <button
          type="submit"
          className="nm-auth-btn nm-auth-btn--primary"
          disabled={submitting || googleLoading || !isConfigured}
        >
          {submitting ? (
            <>
              <span className="nm-auth-spinner" aria-hidden="true" />
              Creating account...
            </>
          ) : (
            'Create Account'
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
        Already have an account?{' '}
        <Link to="/login" className="nm-auth-link">
          Sign in
        </Link>
      </div>
    </AuthShell>
  );
}
