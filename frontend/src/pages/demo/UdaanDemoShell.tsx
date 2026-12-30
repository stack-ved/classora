import React from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useTheme } from '../../hooks/useTheme';
import { LanguageToggle } from '../../context/LanguageContext';
import { useUdaanDemo } from '../../demo/UdaanDemoContext';
import ClassoraLogo from '../../components/brand/ClassoraLogo';
import { Button } from '../../components/ui';

export type DemoPortalKey = 'home' | 'teacher' | 'student' | 'guardian';

interface UdaanDemoShellProps {
  activePortal: DemoPortalKey;
  children: React.ReactNode;
}

const PORTALS: { key: Exclude<DemoPortalKey, 'home'>; labelKey: string; path: string }[] = [
  { key: 'teacher', labelKey: 'common.teacher', path: '/udaan-demo/teacher' },
  { key: 'student', labelKey: 'common.student', path: '/udaan-demo/student' },
  { key: 'guardian', labelKey: 'common.guardian', path: '/udaan-demo/guardian' },
];

export default function UdaanDemoShell({
  activePortal,
  children,
}: UdaanDemoShellProps): React.ReactElement {
  const { t } = useTranslation();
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
            <span className="ud-demo-pill">{t('demo.pill')}</span>
          </div>

          <nav className="ud-portal-switcher" aria-label="Demo portal switcher">
            {activePortal !== 'home' && (
              <Button variant="secondary" size="sm" onClick={() => navigate('/udaan-demo')}>
                &larr; {t('common.backToDemoHome')}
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
                {t(portal.labelKey)}
              </button>
            ))}
          </nav>

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
            <LanguageToggle />
            <Button variant="secondary" size="sm" onClick={resetDemo}>
              {t('common.resetDemo')}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
            >
              {theme === 'light' ? t('common.dark') : t('common.light')}
            </Button>
            <Button variant="secondary" size="sm" onClick={() => navigate('/')}>
              {t('common.mainSite')}
            </Button>
          </div>
        </div>
      </header>

      <main className="ud-main">{children}</main>

      {toast && (
        <div className="ud-toast" role="status" aria-live="polite">
          <span>{toast}</span>
          <Button variant="secondary" size="sm" onClick={clearToast}>
            {t('common.dismiss')}
          </Button>
        </div>
      )}
    </div>
  );
}
