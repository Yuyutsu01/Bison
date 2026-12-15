import { describe, expect, it } from 'vitest';
import { defaultRange, type Coverage } from './dateRange';

const cov: Coverage[] = [
  {
    timeframe: '5m',
    source: 'yahoo',
    is_adjusted: true,
    first_ts: '2026-10-01 09:15:00',
    last_ts: '2026-12-12 15:25:00',
    row_count: 100,
  },
];

describe('defaultRange', () => {
  it('returns the coverage dates of the matching timeframe', () => {
    expect(defaultRange(cov, '5m')).toEqual({ start: '2026-10-01', end: '2026-12-12' });
  });
  it('handles ISO timestamps with a T', () => {
    const iso = [{ ...cov[0], first_ts: '2026-10-01T09:15:00', last_ts: '2026-12-12T15:25:00+05:30' }];
    expect(defaultRange(iso, '5m')).toEqual({ start: '2026-10-01', end: '2026-12-12' });
  });
  it('returns null when the timeframe has no coverage', () => {
    expect(defaultRange(cov, '1h')).toBeNull();
  });
});
