import React from 'react';
import { Link } from 'react-router-dom';
import ClassoraLogo from '../brand/ClassoraLogo';

interface FooterProps {
  variant?: 'full' | 'compact';
}

export default function Footer({ variant = 'full' }: FooterProps): React.ReactElement {
  const year = new Date().getFullYear();

  if (variant === 'compact') {
    return (
      <footer className="cl-footer cl-footer--compact">
        <div className="cl-footer__bottom">
          <span>
            &copy; {year} Classora &mdash; Empowering educators with intelligent tools for better
            teaching and learning.
          </span>
          <span>Teachers retain final authority over all marks and published feedback.</span>
        </div>
      </footer>
    );
  }

  return (
    <footer className="cl-footer">
      <div className="cl-footer__inner">
        <div className="cl-footer__grid">
          <div>
            <ClassoraLogo size="md" />
            <p style={{ marginTop: '0.85rem', fontSize: '0.875rem', maxWidth: '300px' }}>
              A smarter way to teach. A better way to learn. Classora helps teachers understand
              student reasoning, verify mathematical steps, and publish clear feedback.
            </p>
          </div>

          <div>
            <div className="cl-footer__col-title">Platform</div>
            <ul className="cl-footer__links">
              <li>
                <a href="#overview">Overview</a>
              </li>
              <li>
                <a href="#workflow">How It Works</a>
              </li>
              <li>
                <a href="#subjects">Multi-Subject Vision</a>
              </li>
              <li>
                <a href="#security">Security &amp; Teacher Authority</a>
              </li>
            </ul>
          </div>

          <div>
            <div className="cl-footer__col-title">Workspaces</div>
            <ul className="cl-footer__links">
              <li>
                <Link to="/login">Teacher Sign In</Link>
              </li>
              <li>
                <Link to="/login">Student Sign In</Link>
              </li>
              <li>
                <Link to="/register">Create Account</Link>
              </li>
              <li>
                <Link to="/forgot-password">Password Recovery</Link>
              </li>
            </ul>
          </div>

          <div>
            <div className="cl-footer__col-title">About &amp; Contact</div>
            <ul className="cl-footer__links">
              <li>
                <span>Built for transparent, teacher-led grading</span>
              </li>
              <li>
                <span>Mathematics live &bull; Additional subjects planned</span>
              </li>
              <li>
                <span>Contact: institution-support (prototype)</span>
              </li>
            </ul>
          </div>
        </div>

        <div className="cl-footer__bottom">
          <span>
            &copy; {year} Classora &mdash; Empowering educators with intelligent tools for better
            teaching and learning.
          </span>
          <span>All rights reserved.</span>
        </div>
      </div>
    </footer>
  );
}
