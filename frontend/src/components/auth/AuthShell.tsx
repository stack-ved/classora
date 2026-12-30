import React from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import ClassoraLogo from '../brand/ClassoraLogo';
import { LanguageToggle } from '../../context/LanguageContext';
import '../../styles/auth-glass.css';

interface AuthShellProps {
  title: string;
  subtitle: string;
  wide?: boolean;
  children: React.ReactNode;
}

export function GoogleIcon(): React.ReactElement {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#EA4335"
        d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
      />
      <path
        fill="#4285F4"
        d="M23.49 12.27c0-.79-.07-1.54-.19-2.27H12v4.51h6.47c-.29 1.48-1.14 2.73-2.4 3.58l3.76 2.92c2.2-2.02 3.66-5 3.66-8.74z"
      />
      <path
        fill="#FBBC05"
        d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l3.66-2.84z"
      />
      <path
        fill="#34A853"
        d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.76-2.92c-.98.66-2.23 1.06-3.52 1.06-2.86 0-5.29-1.93-6.16-4.53L2.18 16.93C3.99 20.53 7.7 23 12 23z"
      />
    </svg>
  );
}

export default function AuthShell({
  title,
  subtitle,
  wide = false,
  children,
}: AuthShellProps): React.ReactElement {
  const { t } = useTranslation();
  const year = new Date().getFullYear();

  return (
    <div className="nm-auth-viewport">
      {/* Cinematic dark-studio atmospheric lighting & abstract light streaks */}
      <div className="nm-auth-studio-glow nm-auth-studio-glow--1" aria-hidden="true" />
      <div className="nm-auth-studio-glow nm-auth-studio-glow--2" aria-hidden="true" />
      <div className="nm-auth-light-streak nm-auth-light-streak--1" aria-hidden="true" />
      <div className="nm-auth-light-streak nm-auth-light-streak--2" aria-hidden="true" />

      {/* Subtle blue & indigo ambient light particles */}
      <div className="nm-auth-particles" aria-hidden="true">
        <span className="nm-auth-particle nm-auth-particle--1" />
        <span className="nm-auth-particle nm-auth-particle--2" />
        <span className="nm-auth-particle nm-auth-particle--3" />
        <span className="nm-auth-particle nm-auth-particle--4" />
        <span className="nm-auth-particle nm-auth-particle--5" />
        <span className="nm-auth-particle nm-auth-particle--6" />
      </div>

      <main className={`nm-auth-card ${wide ? 'nm-auth-card--wide' : ''}`}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.5rem', marginBottom: '1rem' }}>
          <Link to="/" className="nm-auth-brand" style={{ marginBottom: 0 }}>
            <ClassoraLogo size="md" />
          </Link>
          <LanguageToggle />
        </div>

        <h1 className="nm-auth-title">{title}</h1>
        <p className="nm-auth-subtitle">{subtitle}</p>

        {children}
      </main>

      <p className="nm-auth-caption">
        &copy; {year} Classora &middot; {t('common.tagline')}
      </p>
    </div>
  );
}
