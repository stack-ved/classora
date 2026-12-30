import React, { useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { useAuth, type AccountType } from '../../context/AuthContext';
import { apiClient, ApiError } from '../../services/apiClient';
import AuthShell from '../../components/auth/AuthShell';

const EMAIL_REGEX = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

export default function OnboardingPage(): React.ReactElement {
  const {
    loading,
    isAuthenticated,
    user,
    accountType: existingType,
    fullName: existingName,
    completeOnboarding,
    signOut,
  } = useAuth();
  const navigate = useNavigate();

  const [selectedType, setSelectedType] = useState<AccountType>('student');
  const [displayName, setDisplayName] = useState(existingName || '');
  const [guardianName, setGuardianName] = useState('');
  const [guardianEmail, setGuardianEmail] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!loading && !isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  if (!loading && isAuthenticated && existingType === 'teacher') {
    return <Navigate to="/teacher" replace />;
  }
  if (!loading && isAuthenticated && existingType === 'guardian') {
    return <Navigate to="/guardian" replace />;
  }

  const handleContinue = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (displayName.trim().length < 2) {
      setError('Please enter your full name.');
      return;
    }

    if (selectedType === 'student') {
      if (guardianName.trim().length < 2) {
        setError("Please enter your guardian's full name.");
        return;
      }
      const cleanGuardianEmail = guardianEmail.trim().toLowerCase();
      if (!cleanGuardianEmail || !EMAIL_REGEX.test(cleanGuardianEmail)) {
        setError('Please enter a valid guardian email address.');
        return;
      }
    }

    setSubmitting(true);
    const { error: saveErr } = await completeOnboarding(selectedType, displayName.trim());
    if (saveErr) {
      setSubmitting(false);
      setError(saveErr);
      return;
    }

    if (selectedType === 'teacher') {
      setSubmitting(false);
      navigate('/teacher', { replace: true });
      return;
    }

    if (selectedType === 'guardian') {
      setSubmitting(false);
      navigate('/guardian', { replace: true });
      return;
    }

    // Mandatory Guardian Verification for Google OAuth / new student onboarding
    try {
      await apiClient.initiateGuardianVerification({
        student_name: displayName.trim(),
        guardian_name: guardianName.trim(),
        guardian_email: guardianEmail.trim().toLowerCase(),
      });
      setSubmitting(false);
      navigate('/guardian-verification-pending', { replace: true });
    } catch (err) {
      setSubmitting(false);
      setError(
        err instanceof ApiError
          ? err.detail
          : 'Unable to send guardian verification email. Please verify the address and try again.'
      );
    }
  };

  return (
    <AuthShell
      title="Complete your setup"
      subtitle="Choose how you will use Classora so we can tailor your workspace."
      wide
    >
      {error && (
        <div className="nm-auth-alert nm-auth-alert--error" role="alert">
          {error}
        </div>
      )}

      <form className="nm-auth-form" onSubmit={(e) => void handleContinue(e)}>
        <div className="nm-auth-field">
          <label className="nm-auth-label" htmlFor="onboard-name">
            Display name
          </label>
          <input
            id="onboard-name"
            type="text"
            className="nm-auth-input"
            placeholder="Your full name"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            disabled={submitting}
            required
          />
        </div>

        <div className="nm-auth-field">
          <span className="nm-auth-label">I am joining as a</span>
          <div className="nm-auth-role-grid" role="radiogroup" aria-label="Account type">
            <button
              type="button"
              role="radio"
              aria-checked={selectedType === 'student'}
              className={`nm-auth-role-card ${selectedType === 'student' ? 'nm-auth-role-card--active' : ''}`}
              onClick={() => setSelectedType('student')}
              disabled={submitting}
            >
              <span className="nm-auth-role-card__title">Student</span>
              <span className="nm-auth-role-card__desc">
                Enroll in classrooms, upload solutions, and view released teacher feedback.
              </span>
            </button>

            <button
              type="button"
              role="radio"
              aria-checked={selectedType === 'teacher'}
              className={`nm-auth-role-card ${selectedType === 'teacher' ? 'nm-auth-role-card--active' : ''}`}
              onClick={() => setSelectedType('teacher')}
              disabled={submitting}
            >
              <span className="nm-auth-role-card__title">Teacher</span>
              <span className="nm-auth-role-card__desc">
                Manage classrooms, extract exam questions, review AI steps, and publish marks.
              </span>
            </button>

            <button
              type="button"
              role="radio"
              aria-checked={selectedType === 'guardian'}
              className={`nm-auth-role-card ${selectedType === 'guardian' ? 'nm-auth-role-card--active' : ''}`}
              onClick={() => setSelectedType('guardian')}
              disabled={submitting}
              style={{ gridColumn: '1 / -1' }}
            >
              <span className="nm-auth-role-card__title">Parent / Guardian</span>
              <span className="nm-auth-role-card__desc">
                Monitor your child&apos;s attendance, assignments, and teacher-published feedback after school verification.
              </span>
            </button>
          </div>
        </div>

        {selectedType === 'student' && (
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
            {user?.email && (
              <div style={{ fontSize: '0.82rem', color: '#94a3b8' }}>
                Authenticated student email: <strong style={{ color: '#e2e8f0' }}>{user.email}</strong>
              </div>
            )}
            <p style={{ margin: 0, fontSize: '0.84rem', color: '#cbd5e1', lineHeight: 1.5 }}>
              Your guardian&apos;s email address is required. We will send a verification link to
              confirm the address before completing your registration.
            </p>
            <div className="nm-auth-field" style={{ marginBottom: 0 }}>
              <label className="nm-auth-label" htmlFor="onboard-guardian-name">
                Guardian full name *
              </label>
              <input
                id="onboard-guardian-name"
                type="text"
                className="nm-auth-input"
                placeholder="e.g. Sita Sharma"
                value={guardianName}
                onChange={(e) => setGuardianName(e.target.value)}
                disabled={submitting}
                required
              />
            </div>
            <div className="nm-auth-field" style={{ marginBottom: 0 }}>
              <label className="nm-auth-label" htmlFor="onboard-guardian-email">
                Guardian email address *
              </label>
              <input
                id="onboard-guardian-email"
                type="email"
                className="nm-auth-input"
                placeholder="guardian@example.com"
                value={guardianEmail}
                onChange={(e) => setGuardianEmail(e.target.value)}
                disabled={submitting}
                required
              />
            </div>
          </div>
        )}

        <button
          type="submit"
          className="nm-auth-btn nm-auth-btn--primary"
          disabled={submitting}
        >
          {submitting ? (
            <>
              <span className="nm-auth-spinner" aria-hidden="true" />
              {selectedType === 'student'
                ? 'Sending guardian verification...'
                : 'Saving workspace preference...'}
            </>
          ) : selectedType === 'teacher' ? (
            'Continue to Teacher Workspace'
          ) : selectedType === 'guardian' ? (
            'Continue to Guardian Portal'
          ) : (
            'Send Guardian Verification Email'
          )}
        </button>
      </form>

      <div className="nm-auth-footer">
        <button
          type="button"
          className="nm-auth-link"
          style={{ background: 'none', border: 'none', cursor: 'pointer' }}
          onClick={() => void signOut()}
        >
          Sign out and switch account
        </button>
      </div>
    </AuthShell>
  );
}
