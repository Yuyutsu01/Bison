'use client';

import { Suspense } from 'react';
import AuthCard from '../../components/AuthCard';

export default function Page() {
  return (
    <Suspense fallback={null}>
      <AuthCard mode="register" />
    </Suspense>
  );
}
