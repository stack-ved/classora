import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import AuthShell from './AuthShell';

export type AllowedRole = 'student' | 'teacher' | 'guardian' | 'administrator';

interface ProtectedRouteProps {
  children: React.ReactNode;
  allowedRoles?: AllowedRole[];
}

/**
 * Protects application workspaces from unauthenticated and unauthorized access.
 * - Restores the verified Supabase session before deciding to redirect.
 * - Redirects authenticated users without an assigned role to /onboarding.
 * - Enforces role separation across student, teacher, and administrator workspaces.
 */
export default function ProtectedRoute({
  children,
  allowedRoles,
}: ProtectedRouteProps): React.ReactElement {
  const { loading, isAuthenticated, accountType } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <AuthShell title="Restoring session" subtitle="Verifying your Classora account...">
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '0.75rem',
            padding: '1rem 0',
            color: '#cbd5e1',
          }}
          role="status"
        >
          <span className="nm-auth-spinner" aria-hidden="true" />
          Loading workspace...
        </div>
      </AuthShell>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  if (!accountType) {
    return <Navigate to="/onboarding" replace />;
  }

  if (allowedRoles && !allowedRoles.includes(accountType)) {
    const fallback =
      accountType === 'teacher'
        ? '/teacher'
        : accountType === 'guardian'
          ? '/guardian'
          : accountType === 'administrator'
            ? '/admin'
            : '/student';
    return <Navigate to={fallback} replace />;
  }

  return <>{children}</>;
}
