import React from 'react';

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  id: string;
  label: string;
  error?: string;
  helperText?: string;
}

export const Input: React.FC<InputProps> = ({
  id,
  label,
  error,
  helperText,
  disabled = false,
  className = '',
  ...props
}) => {
  const errorId = error ? `${id}-error` : undefined;
  const helperId = helperText ? `${id}-helper` : undefined;
  const describedBy = [errorId, helperId].filter(Boolean).join(' ') || undefined;

  const wrapperClasses = ['nm-input-group', error ? 'nm-input-group--error' : '', className]
    .filter(Boolean)
    .join(' ');

  return (
    <div className={wrapperClasses}>
      <label htmlFor={id} className="nm-input__label">
        {label}
      </label>
      <input
        id={id}
        className="nm-input__field"
        disabled={disabled}
        aria-invalid={Boolean(error)}
        aria-describedby={describedBy}
        {...props}
      />
      {error && (
        <p id={errorId} className="nm-input__error" role="alert">
          {error}
        </p>
      )}
      {!error && helperText && (
        <p id={helperId} className="nm-input__helper">
          {helperText}
        </p>
      )}
    </div>
  );
};

export default Input;

