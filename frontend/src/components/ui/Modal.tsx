import React, { useEffect } from 'react';

interface ModalProps {
  open: boolean;
  title: string;
  subtitle?: string;
  onClose: () => void;
  children: React.ReactNode;
  footer?: React.ReactNode;
}

export function Modal({
  open,
  title,
  subtitle,
  onClose,
  children,
  footer,
}: ModalProps): React.ReactElement | null {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="cl-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="cl-modal-title"
      onClick={onClose}
    >
      <div className="cl-modal" onClick={(e) => e.stopPropagation()}>
        <div className="cl-modal__header">
          <div>
            <h2 id="cl-modal-title" className="cl-modal__title">
              {title}
            </h2>
            {subtitle && <p className="cl-modal__subtitle">{subtitle}</p>}
          </div>
          <button
            type="button"
            className="cl-icon-btn"
            onClick={onClose}
            aria-label="Close dialog"
          >
            &times;
          </button>
        </div>
        <div className="cl-modal__body">{children}</div>
        {footer && <div className="cl-modal__footer">{footer}</div>}
      </div>
    </div>
  );
}
