import React from 'react';

export interface ToastProps {
  tone?: 'info' | 'success' | 'warning' | 'error';
  message: string;
  onDismiss?: () => void;
}

export function Toast({
  tone = 'info',
  message,
  onDismiss,
}: ToastProps): React.ReactElement {
  return (
    <div className={`cl-toast cl-toast--${tone}`} role="status" aria-live="polite">
      <span>{message}</span>
      {onDismiss && (
        <button
          type="button"
          className="cl-toast__close"
          onClick={onDismiss}
          aria-label="Dismiss notification"
        >
          &times;
        </button>
      )}
    </div>
  );
}
