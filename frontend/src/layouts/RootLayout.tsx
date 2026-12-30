import React, { useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useTheme } from '../hooks/useTheme';
import { useAuth } from '../context/AuthContext';
import { useDemoAuth } from '../context/DemoAuthContext';
import { LanguageToggle, useLanguage } from '../context/LanguageContext';
import ClassoraLogo from '../components/brand/ClassoraLogo';
import Footer from '../components/layout/Footer';
import { Badge, Button } from '../components/ui';

interface NavItem {
  to: string;
  label: string;
  end?: boolean;
  icon: React.ReactNode;
}

const IconGrid = (
  <svg className="cl-sidebar__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
    <rect x="3" y="3" width="7" height="7" rx="1.5" />
    <rect x="14" y="3" width="7" height="7" rx="1.5" />
    <rect x="3" y="14" width="7" height="7" rx="1.5" />
    <rect x="14" y="14" width="7" height="7" rx="1.5" />
  </svg>
);

const IconUsers = (
  <svg className="cl-sidebar__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
    <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
    <circle cx="9" cy="7" r="4" />
    <path d="M22 21v-2a4 4 0 0 0-3-3.87" />
    <path d="M16 3.13a4 4 0 0 1 0 7.75" />
  </svg>
);

const IconFile = (
  <svg className="cl-sidebar__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
    <polyline points="14 2 14 8 20 8" />
    <line x1="8" y1="13" x2="16" y2="13" />
    <line x1="8" y1="17" x2="13" y2="17" />
  </svg>
);

const IconPlus = (
  <svg className="cl-sidebar__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
    <circle cx="12" cy="12" r="9" />
    <line x1="12" y1="8" x2="12" y2="16" />
    <line x1="8" y1="12" x2="16" y2="12" />
  </svg>
);

const IconCheck = (
  <svg className="cl-sidebar__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
    <path d="M9 11l3 3L22 4" />
    <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" />
  </svg>
);

const IconAward = (
  <svg className="cl-sidebar__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
    <circle cx="12" cy="8" r="6" />
    <path d="M15.477 12.89 17 22l-5-3-5 3 1.523-9.11" />
  </svg>
);

const TEACHER_NAV: NavItem[] = [
  { to: '/teacher', label: 'nav.dailyDesk', end: true, icon: IconGrid },
  { to: '/teacher/classrooms', label: 'nav.myClasses', icon: IconUsers },
  { to: '/teacher/assignments', label: 'nav.assignments', end: true, icon: IconFile },
  { to: '/teacher/assignments/new', label: 'nav.createAssignment', icon: IconPlus },
  { to: '/teacher/practicals', label: 'nav.practicals', icon: IconCheck },
  { to: '/teacher/review-queue', label: 'nav.reviewQueue', icon: IconCheck },
  { to: '/teacher/released', label: 'nav.publishedFeedback', icon: IconAward },
  { to: '/teacher/discussions', label: 'nav.studentDiscussions', icon: IconUsers },
];

const STUDENT_NAV: NavItem[] = [
  { to: '/student', label: 'nav.myLearning', end: true, icon: IconGrid },
  { to: '/student/assignments', label: 'nav.myAssignments', icon: IconFile },
  { to: '/student/submissions', label: 'nav.submittedWork', icon: IconCheck },
  { to: '/student/results', label: 'nav.teacherFeedback', icon: IconAward },
  { to: '/student/portfolio', label: 'nav.studentProgress', icon: IconUsers },
  { to: '/student/discussions', label: 'nav.studentDiscussions', icon: IconFile },
  { to: '/join-class', label: 'nav.joinClass', icon: IconPlus },
];

const GUARDIAN_NAV: NavItem[] = [
  { to: '/guardian', label: 'nav.guardianDashboard', end: true, icon: IconGrid },
];

const ADMIN_NAV: NavItem[] = [
  { to: '/admin', label: 'nav.adminOverview', end: true, icon: IconGrid },
];

export default function RootLayout(): React.ReactElement {
  const { theme, toggleTheme } = useTheme();
  const { t } = useLanguage();
  const { isAuthenticated, fullName, user, accountType, signOut } = useAuth();
  const { backendStatus, actor, clearActor } = useDemoAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  // Close mobile drawer on route change
  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  // Close mobile drawer on Escape
  useEffect(() => {
    if (!mobileOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMobileOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [mobileOpen]);

  // Public landing page renders its own dedicated full-bleed Classora landing layout
  if (location.pathname === '/') {
    return <Outlet />;
  }

  const effectiveRole = actor?.role ?? accountType;
  const navItems =
    effectiveRole === 'teacher'
      ? TEACHER_NAV
      : effectiveRole === 'guardian'
        ? GUARDIAN_NAV
        : effectiveRole === 'administrator'
          ? ADMIN_NAV
          : effectiveRole === 'student'
            ? STUDENT_NAV
            : [];
  const displayName = fullName || actor?.label || user?.email || 'Account';
  const initials = displayName
    .replace(/\([^)]*\)/g, '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || '')
    .join('');

  const handleSignOut = async () => {
    clearActor();
    await signOut();
    navigate('/login');
  };

  return (
    <div className="cl-app-shell">
      <div className="cl-studio-bg" aria-hidden="true">
        <div className="cl-studio-bg__glow cl-studio-bg__glow--1" />
        <div className="cl-studio-bg__glow cl-studio-bg__glow--2" />
        <div className="cl-studio-bg__streak" />
      </div>
      {mobileOpen && (
        <div
          className="cl-drawer-backdrop"
          onClick={() => setMobileOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside
        className={`cl-sidebar ${collapsed ? 'cl-sidebar--collapsed' : ''} ${
          mobileOpen ? 'cl-sidebar--mobile-open' : ''
        }`}
        aria-label="Primary Sidebar Navigation"
      >
        <div className="cl-sidebar__header">
          <Link to="/" style={{ textDecoration: 'none' }}>
            <ClassoraLogo compact={collapsed} size="sm" />
          </Link>
          <button
            type="button"
            className="cl-icon-btn cl-desktop-collapse-btn"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? '›' : '‹'}
          </button>
        </div>

        <nav className="cl-sidebar__nav">
          {navItems.length > 0 && (
            <div>
              {!collapsed && (
                <div className="cl-sidebar__group-label">
                  {effectiveRole === 'teacher'
                    ? t('nav.teacherWorkspace')
                    : effectiveRole === 'guardian'
                      ? t('nav.guardianWorkspace')
                      : effectiveRole === 'administrator'
                        ? t('nav.adminWorkspace')
                        : t('nav.studentWorkspace')}
                </div>
              )}
              <ul className="cl-sidebar__list">
                {navItems.map((item) => (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      end={item.end}
                      className={({ isActive }) =>
                        `cl-sidebar__link ${isActive ? 'cl-sidebar__link--active' : ''}`
                      }
                      title={collapsed ? t(item.label) : undefined}
                    >
                      {item.icon}
                      {!collapsed && <span>{t(item.label)}</span>}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </nav>

        <div className="cl-sidebar__footer">
          <div className="cl-sidebar__user">
            <span className="cl-avatar" aria-hidden="true">
              {initials || 'C'}
            </span>
            {!collapsed && (
              <div className="cl-sidebar__user-meta">
                <div className="cl-sidebar__user-name">{displayName}</div>
                <div className="cl-sidebar__user-role">{effectiveRole || 'Member'}</div>
              </div>
            )}
          </div>
          {!collapsed && (
            <Button variant="secondary" size="sm" onClick={() => void handleSignOut()}>
              {t('common.signOut')}
            </Button>
          )}
        </div>
      </aside>

      <div
        className={`cl-workspace-main ${collapsed ? 'cl-workspace-main--collapsed' : ''}`}
      >

        <header className="cl-topbar">
          <div className="cl-topbar__left">
            <button
              type="button"
              className="cl-icon-btn cl-mobile-menu-btn"
              onClick={() => setMobileOpen((o) => !o)}
              aria-label="Open navigation menu"
              aria-expanded={mobileOpen}
            >
              &#9776;
            </button>
            <Badge
              variant={
                backendStatus === 'connected'
                  ? 'success'
                  : backendStatus === 'checking'
                    ? 'neutral'
                    : 'error'
              }
              size="sm"
            >
              {backendStatus === 'connected'
                ? t('common.systemOnline')
                : backendStatus === 'checking'
                  ? t('common.connecting')
                  : t('common.apiOffline')}
            </Badge>
          </div>

          <div className="cl-topbar__right">
            <LanguageToggle />
            <Button
              variant="secondary"
              size="sm"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
              aria-pressed={theme === 'dark'}
            >
              {theme === 'light' ? t('common.dark') : t('common.light')}
            </Button>
            {isAuthenticated ? (
              <Button variant="secondary" size="sm" onClick={() => void handleSignOut()}>
                {t('common.signOut')}
              </Button>
            ) : (
              <Button variant="primary" size="sm" onClick={() => navigate('/login')}>
                {t('common.signIn')}
              </Button>
            )}
          </div>
        </header>

        <main className="cl-workspace-content">
          <Outlet />
        </main>

        <Footer variant="compact" />
      </div>
    </div>
  );
}
