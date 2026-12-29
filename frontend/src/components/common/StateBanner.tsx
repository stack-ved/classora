import React from 'react';
import { Button } from '../ui';

export function LoadingState({
  message = 'Loading...',
}: {
  message?: string;
}): React.ReactElement {
  return (
    <div className="nm-state-box" role="status" aria-live="polite">
      <div className="nm-spinner" aria-hidden="true" />
      <span>{message}</span>
    </div>
  );
}

export function ErrorBanner({
  title = 'Something went wrong',
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}): React.ReactElement {
  return (
    <div className="nm-alert nm-alert--error" role="alert">
      <div className="nm-alert__content">
        <strong>{title}</strong>
        <p>{message}</p>
      </div>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  );
}

export function InfoBanner({
  title,
  message,
  tone = 'info',
}: {
  title?: string;
  message: string;
  tone?: 'info' | 'warning' | 'success';
}): React.ReactElement {
  return (
    <div className={`nm-alert nm-alert--${tone}`} role="status">
      <div className="nm-alert__content">
        {title && <strong>{title}</strong>}
        <p>{message}</p>
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}): React.ReactElement {
  return (
    <div className="nm-empty-state">
      <h3>{title}</h3>
      <p>{description}</p>
      {action && <div style={{ marginTop: 'var(--space-4)' }}>{action}</div>}
    </div>
  );
}
