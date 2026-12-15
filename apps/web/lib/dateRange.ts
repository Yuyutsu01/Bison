import type { Coverage } from './api';

export type { Coverage };

/** First/last stored bar of the given timeframe as YYYY-MM-DD, or null when nothing is stored. */
export function defaultRange(cov: Coverage[], timeframe: string): { start: string; end: string } | null {
  const row = cov.find((c) => c.timeframe === timeframe);
  if (!row || !row.first_ts || !row.last_ts) return null;
  // Timestamps are naive IST wall-clock, "YYYY-MM-DD HH:MM:SS" or ISO with a T; the date is the first 10 chars.
  return { start: row.first_ts.slice(0, 10), end: row.last_ts.slice(0, 10) };
}
