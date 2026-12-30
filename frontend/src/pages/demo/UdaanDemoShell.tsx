import React from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useTheme } from '../../hooks/useTheme';
import { LanguageToggle } from '../../context/LanguageContext';
import { useUdaanDemo } from '../../demo/UdaanDemoContext';
import ClassoraLogo from '../../components/brand/ClassoraLogo';
import { Button } from '../../components/ui';

export type DemoPortalKey = 'home' | 'teacher' | 'student' | 'guardian' | 'admin';

interface UdaanDemoShellProps {
  activePortal: DemoPortalKey;
  children: React.ReactNode;
}

const PORTALS: { key: Exclude<DemoPortalKey, 'home'>; label: string; path: string }[] = [
  { key: 'teacher', label: 'Teacher', path: '/udaan-demo/teacher' },
  { key: 'student', label: 'Student', path: '/udaan-demo/student' },
  { key: 'guardian', label: 'Guardian', path: '/udaan-demo/guardian' },
  { key: 'admin', label: 'Admin', path: '/udaan-demo/admin' },
];

export default function UdaanDemoShell({
  activePortal,
  children,
}: UdaanDemoShellProps): React.ReactElement {
  const { theme, toggleTheme } = useTheme();
  const { toast, clearToast, resetDemo } = useUdaanDemo();
  const navigate = useNavigate();

  return (
    <div className="ud-shell">
      <header className="ud-topbar">
        <div className="ud-topbar__inner">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap' }}>
            <Link to="/udaan-demo" style={{ textDecoration: 'none' }}>
              <ClassoraLogo size="sm" />
            </Link>
            <span className="ud-demo-pill">DEMO · UDAAN Judges Sandbox</span>
          </div>

          <nav className="ud-portal-switcher" aria-label="Demo portal switcher">
            {activePortal !== 'home' && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => navigate('/udaan-demo')}
              >
                &larr; Back to Demo Home
              </Button>
            )}
            {PORTALS.map((portal) => (
              <button
                key={portal.key}
                type="button"
                className={`ud-portal-tab ${
                  activePortal === portal.key ? 'ud-portal-tab--active' : ''
                }`}
                onClick={() => navigate(portal.path)}
              >
                {portal.label}
              </button>
            ))}
          </nav>

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
            <LanguageToggle />
            <Button variant="secondary" size="sm" onClick={resetDemo}>
              Reset Demo
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
            >
              {theme === 'light' ? 'Dark' : 'Light'}
            </Button>
            <Button variant="secondary" size="sm" onClick={() => navigate('/')}>
              Main Site
            </Button>
          </div>
        </div>
      </header>

      <main className="ud-main">{children}</main>

      {toast && (
        <div className="ud-toast" role="status" aria-live="polite">
          <span>{toast}</span>
          <Button variant="secondary" size="sm" onClick={clearToast}>
            Dismiss
          </Button>
        </div>
      )}
    </div>
  );
}
