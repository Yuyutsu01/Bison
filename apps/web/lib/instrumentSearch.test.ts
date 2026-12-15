import { describe, expect, it } from 'vitest';
import { builderSearchParams, instrumentQuery } from './instrumentSearch';

describe('instrument search params', () => {
  it('restricts the builder to EQ and INDEX', () => {
    expect(builderSearchParams(' rel ')).toEqual({ q: 'rel', segment: 'EQ,INDEX', limit: 12 });
    expect(builderSearchParams('')).toEqual({ segment: 'EQ,INDEX' });
  });

  it('joins a segment list and passes a single segment through', () => {
    expect(instrumentQuery({ segment: ['FUT', 'OPT'] })).toEqual({ segment: 'FUT,OPT' });
    expect(instrumentQuery({ q: 'x', segment: 'EQ' })).toEqual({ q: 'x', segment: 'EQ' });
    expect(instrumentQuery({ limit: 5 })).toEqual({ limit: 5 });
  });
});
