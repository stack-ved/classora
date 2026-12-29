import React from 'react';
import { Link } from 'react-router-dom';
import { Card, Badge, Button } from '../../components/ui';

export default function TeacherPlaceholderPage(): React.ReactElement {
  return (
    <Card
      as="section"
      title="Teacher Workspace"
      subtitle="Examination Management & Rubric Authoring"
      footer={
        <Link to="/" style={{ textDecoration: 'none' }}>
          <Button variant="outline" size="sm">
            &larr; Return to Home
          </Button>
        </Link>
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
        <p style={{ color: 'var(--color-text-muted)', margin: 0 }}>
          This workspace will host exam creation, model answer uploads, AI-proposed rubric curation, version locking, and student evaluation reviews.
        </p>

        <div
          style={{
            padding: 'var(--space-4)',
            backgroundColor: 'var(--color-surface-hover)',
            borderRadius: 'var(--radius-md)',
            border: '1px solid var(--color-border)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)', marginBottom: 'var(--space-2)' }}>
            <Badge variant="warning" size="sm">
              Status: Planned
            </Badge>
            <span style={{ fontSize: 'var(--text-xs)', fontWeight: 'var(--font-semibold)' }}>
              Milestone 3 &ndash; Milestone 5
            </span>
          </div>
          <p style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-muted)', margin: 0 }}>
            Exam setup, rubric validation gates, and teacher override workflows will be implemented in subsequent milestones following Supabase database and authentication integration.
          </p>
        </div>
      </div>
    </Card>
  );
}
