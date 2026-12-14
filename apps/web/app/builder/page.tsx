'use client';

import { Suspense } from 'react';
import VisualBuilder from '../../components/VisualBuilder';
import { RequireAuth } from '../../lib/auth';

export default function BuilderPage() {
  return (
    <RequireAuth>
      <Suspense fallback={null}>
        <VisualBuilder />
      </Suspense>
    </RequireAuth>
  );
}
