import React, { useEffect, useState } from 'react';
import { Navigate, Outlet, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useDemoAuth } from '../context/DemoAuthContext';
import { apiClient } from '../services/apiClient';
import { Button, Card } from '../components/ui';

export default function StudentLayout(): React.ReactElement {
  const { isAuthenticated, accountType } = useAuth();
  const { actor } = useDemoAuth();
  const navigate = useNavigate();
  const [needsGuardianVerify, setNeedsGuardianVerify] = useState(false);

  const hasStudentAccess =
    actor?.role === 'student' || (isAuthenticated && accountType === 'student');

  useEffect(() => {
    if (!hasStudentAccess) return;
    apiClient
      .getGuardianVerificationStatus(actor)
      .then((res) => {
        setNeedsGuardianVerify(!res.can_complete_onboarding);
      })
      .catch(() => {
        // Backend 403 remains authoritative even if probe fails
      });
  }, [actor, hasStudentAccess]);

  if (needsGuardianVerify) {
    return <Navigate to="/guardian-verification-pending" replace />;
  }

  if (!hasStudentAccess) {
    return (
      <div style={{ maxWidth: 'var(--container-narrow)', margin: '0 auto' }}>
        <Card
          title="Student Access Required"
          subtitle="Sign in with a Student account to view open assignments, submit work, and see released feedback."
        >
          <p style={{ marginBottom: 'var(--space-4)' }}>
            {isAuthenticated
              ? 'Your account is set up for a Teacher workspace. Return to your Teacher Workbench.'
              : 'Sign in with a Student account to enter the student portal.'}
          </p>
          <div className="nm-actions">
            <Button
              variant="primary"
              onClick={() => navigate(isAuthenticated ? '/teacher' : '/login')}
            >
              {isAuthenticated ? 'Go to Teacher Workbench' : 'Sign In'}
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  return <Outlet />;
}
