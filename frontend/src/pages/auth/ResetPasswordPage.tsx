import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import AuthShell from '../../components/auth/AuthShell';

export default function ResetPasswordPage(): React.ReactElement {
  const { loading, isAuthenticated, updatePassword, signOut } = useAuth();
  const navigate = useNavigate();

  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (password.length < 8) {
      setError('New password must be at least 8 characters long.');
      return;
    }
    if (password !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }

    setSubmitting(true);
    const { error: updateErr } = await updatePassword(password);
    setSubmitting(false);

    if (updateErr) {
      setError(updateErr);
      return;
    }

    setSuccess(true);
    await signOut();
    navigate('/login', {
      replace: true,
      state: { message: 'Your password has been updated. Please sign in with your new password.' },
    });
  };

  return (
    <AuthShell
      title="Set a new password"
      subtitle="Choose a strong password to secure your Classora account."
    >
      {loading ? (
        <div className="nm-auth-alert nm-auth-alert--info" role="status">
          Verifying recovery link...
        </div>
      ) : !isAuthenticated && !success ? (
        <div>
          <div className="nm-auth-alert nm-auth-alert--error" role="alert">
            This password reset link is invalid or has expired. Please request a new reset email.
          </div>
          <Link to="/forgot-password" style={{ textDecoration: 'none' }}>
            <button type="button" className="nm-auth-btn nm-auth-btn--primary">
              Request New Reset Link
            </button>
          </Link>
        </div>
      ) : (
        <form className="nm-auth-form" onSubmit={(e) => void handleSubmit(e)} noValidate>
          {error && (
            <div className="nm-auth-alert nm-auth-alert--error" role="alert">
              {error}
            </div>
          )}

          <div className="nm-auth-field">
            <label className="nm-auth-label" htmlFor="reset-password">
              New password
            </label>
            <div className="nm-auth-input-wrap">
              <input
                id="reset-password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="new-password"
                className="nm-auth-input nm-auth-input--with-toggle"
                placeholder="At least 8 characters"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={submitting}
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
            <label className="nm-auth-label" htmlFor="reset-confirm">
              Confirm new password
            </label>
            <input
              id="reset-confirm"
              type={showPassword ? 'text' : 'password'}
              autoComplete="new-password"
              className="nm-auth-input"
              placeholder="Re-enter your new password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              disabled={submitting}
              required
            />
          </div>

          <button
            type="submit"
            className="nm-auth-btn nm-auth-btn--primary"
            disabled={submitting}
          >
            {submitting ? (
              <>
                <span className="nm-auth-spinner" aria-hidden="true" />
                Updating password...
              </>
            ) : (
              'Update Password'
            )}
          </button>
        </form>
      )}

      <div className="nm-auth-footer">
        <Link to="/login" className="nm-auth-link">
          Return to Sign In
        </Link>
      </div>
    </AuthShell>
  );
}
