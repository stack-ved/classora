import React from 'react';
import { Link } from 'react-router-dom';
import { Card, Badge, Button } from '../../components/ui';

export default function StudentPlaceholderPage(): React.ReactElement {
  return (
    <Card
      as="section"
      title="Student Workspace"
      subtitle="Scorecards, Step Marks & Verified Feedback"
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
          This workspace will present student submissions with step-level mark allocations, SymPy verification confirmations, and instructor annotations.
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
            <Badge variant="success" size="sm">
              Status: Planned
            </Badge>
            <span style={{ fontSize: 'var(--text-xs)', fontWeight: 'var(--font-semibold)' }}>
              Milestone 6 &ndash; Milestone 9
            </span>
          </div>
          <p style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-muted)', margin: 0 }}>
            Student submission ingestion, evidence linking, and published result reporting will be active after teacher grading workflows and Row Level Security policies are established.
          </p>
        </div>
      </div>
    </Card>
  );
}
