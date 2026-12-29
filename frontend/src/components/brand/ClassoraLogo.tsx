import React from 'react';

interface ClassoraLogoProps {
  compact?: boolean;
  size?: 'sm' | 'md' | 'lg';
}

export default function ClassoraLogo({
  compact = false,
  size = 'md',
}: ClassoraLogoProps): React.ReactElement {
  const dim = size === 'sm' ? 28 : size === 'lg' ? 38 : 32;
  const fontSize = size === 'sm' ? '0.98rem' : size === 'lg' ? '1.25rem' : '1.08rem';

  return (
    <span className="cl-brand">
      <span
        className="cl-brand__mark"
        style={{ width: `${dim}px`, height: `${dim}px` }}
        aria-hidden="true"
      >
        <svg
          width={Math.round(dim * 0.56)}
          height={Math.round(dim * 0.56)}
          viewBox="0 0 24 24"
          fill="none"
        >
          <path
            d="M16.8 6.4A7.5 7.5 0 1 0 16.8 17.6"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
          />
          <path
            d="M11.5 12H18.5"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            opacity="0.85"
          />
        </svg>
      </span>
      {!compact && (
        <span className="cl-brand__wordmark" style={{ fontSize }}>
          Classora
        </span>
      )}
    </span>
  );
}
