import React from 'react';

export interface CardProps extends Omit<React.HTMLAttributes<HTMLDivElement>, 'title'> {
  title?: React.ReactNode;
  subtitle?: React.ReactNode;
  footer?: React.ReactNode;
  children: React.ReactNode;
  as?: 'div' | 'section' | 'article';
}

export const Card: React.FC<CardProps> = ({
  title,
  subtitle,
  footer,
  children,
  as: Component = 'div',
  className = '',
  ...props
}) => {
  const classes = ['nm-card', className].filter(Boolean).join(' ');

  return (
    <Component className={classes} {...props}>
      {(title || subtitle) && (
        <header className="nm-card__header">
          {title && <h3 className="nm-card__title">{title}</h3>}
          {subtitle && <p className="nm-card__subtitle">{subtitle}</p>}
        </header>
      )}
      <div className="nm-card__body">{children}</div>
      {footer && <footer className="nm-card__footer">{footer}</footer>}
    </Component>
  );
};

export default Card;
