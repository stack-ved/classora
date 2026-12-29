import React from 'react';
import { Link } from 'react-router-dom';
import { Card, Badge, Button } from '../components/ui';

export default function NotFoundPage(): React.ReactElement {
  return (
    <div style={{ maxWidth: '480px', margin: 'var(--space-12) auto' }}>
      <Card
        as="section"
        title="404 &mdash; Page Not Found"
        subtitle="The requested resource could not be located"
        footer={
          <div style={{ display: 'flex', justifyContent: 'center' }}>
            <Link to="/" style={{ textDecoration: 'none' }}>
              <Button variant="primary" size="md">
                &larr; Return to Home
              </Button>
            </Link>
          </div>
        }
      >
        <div style={{ textAlign: 'center', padding: 'var(--space-4) 0' }}>
          <div style={{ marginBottom: 'var(--space-3)' }}>
            <Badge variant="error" size="md">
              Error 404
            </Badge>
          </div>
          <p style={{ color: 'var(--color-text-muted)', fontSize: 'var(--text-sm)', margin: 0 }}>
            The URL path you entered does not match any route in Classora.
          </p>
        </div>
      </Card>
    </div>
  );
}
