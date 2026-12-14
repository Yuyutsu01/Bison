'use client';

import { useParams } from 'next/navigation';
import BacktestView from '../../../components/PerformanceDashboard';
import { RequireAuth } from '../../../lib/auth';

export default function BacktestResultsPage() {
  const params = useParams();
  const id = params.id as string;
  return <RequireAuth>{id && <BacktestView key={id} id={id} />}</RequireAuth>;
}
