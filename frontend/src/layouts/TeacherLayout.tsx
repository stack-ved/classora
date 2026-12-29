import React from 'react';
import { Outlet, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useDemoAuth } from '../context/DemoAuthContext';
import { Button, Card } from '../components/ui';

export default function TeacherLayout(): React.ReactElement {
  const { isAuthenticated, accountType } = useAuth();
  const { actor } = useDemoAuth();
  const navigate = useNavigate();

  const hasTeacherAccess =
    actor?.role === 'teacher' || (isAuthenticated && accountType === 'teacher');

  if (!hasTeacherAccess) {
    return (
      <div style={{ maxWidth: 'var(--container-narrow)', margin: '0 auto' }}>
        <Card
          title="Teacher Access Required"
          subtitle="Students and unauthenticated visitors cannot access teacher-only workspaces."
        >
          <p style={{ marginBottom: 'var(--space-4)' }}>
            {isAuthenticated
              ? 'Your account is set up for a Student workspace. Return to your Student Dashboard.'
              : 'Sign in with a Teacher account to access classroom management and the teacher evaluation workbench.'}
          </p>
          <div className="nm-actions">
            <Button
              variant="primary"
              onClick={() => navigate(isAuthenticated ? '/student' : '/login')}
            >
              {isAuthenticated ? 'Go to Student Dashboard' : 'Sign In'}
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  return <Outlet />;
}
