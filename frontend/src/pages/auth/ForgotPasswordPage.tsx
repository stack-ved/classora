import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import AuthShell from '../../components/auth/AuthShell';

export default function ForgotPasswordPage(): React.ReactElement {
  const { isConfigured, sendPasswordReset } = useAuth();
  const [email, setEmail] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sentTo, setSentTo] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const trimmed = email.trim();
    if (!trimmed || !trimmed.includes('@')) {
      setError('Please enter a valid email address.');
      return;
    }

    setSubmitting(true);
    const { error: resetErr } = await sendPasswordReset(trimmed);
    setSubmitting(false);

    if (resetErr) {
      setError(resetErr);
      return;
    }
    setSentTo(trimmed);
  };

  return (
    <AuthShell
      title="Reset your password"
      subtitle="Enter your account email and we will send a secure recovery link."
    >
      {error && (
        <div className="nm-auth-alert nm-auth-alert--error" role="alert">
          {error}
        </div>
      )}

      {sentTo ? (
        <div>
          <div className="nm-auth-alert nm-auth-alert--success" role="status">
            If an account exists for <strong>{sentTo}</strong>, a password reset link has been
            sent. Check your inbox and open the link to set a new password.
          </div>
          <Link to="/login" style={{ textDecoration: 'none' }}>
            <button type="button" className="nm-auth-btn nm-auth-btn--primary">
              Back to Sign In
            </button>
          </Link>
        </div>
      ) : (
        <form className="nm-auth-form" onSubmit={(e) => void handleSubmit(e)} noValidate>
          <div className="nm-auth-field">
            <label className="nm-auth-label" htmlFor="forgot-email">
              Email address
            </label>
            <input
              id="forgot-email"
              type="email"
              autoComplete="email"
              className="nm-auth-input"
              placeholder="name@school.edu"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={submitting || !isConfigured}
              required
            />
          </div>

          <button
            type="submit"
            className="nm-auth-btn nm-auth-btn--primary"
            disabled={submitting || !isConfigured}
          >
            {submitting ? (
              <>
                <span className="nm-auth-spinner" aria-hidden="true" />
                Sending reset link...
              </>
            ) : (
              'Send Reset Link'
            )}
          </button>
        </form>
      )}

      <div className="nm-auth-footer">
        Remembered your password?{' '}
        <Link to="/login" className="nm-auth-link">
          Sign in
        </Link>
      </div>
    </AuthShell>
  );
}
