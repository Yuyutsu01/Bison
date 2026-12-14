import { describe, expect, it } from 'vitest';
import { humanize, indicatorLabel, inr, pct, shortTime } from './format';

describe('inr', () => {
  it('formats with Indian digit grouping and explicit signs', () => {
    expect(inr(1234567.891)).toBe('₹12,34,567.89');
    expect(inr(-4214.36)).toBe('−₹4,214.36');
    expect(inr(10, { sign: true })).toBe('+₹10.00');
  });
  it('compacts to lakh and crore', () => {
    expect(inr(1500000, { compact: true })).toBe('₹15.00 L');
    expect(inr(22900000, { compact: true })).toBe('₹2.29 Cr');
  });
  it('renders missing values as an em dash', () => {
    expect(inr(undefined)).toBe('—');
    expect(inr(NaN)).toBe('—');
  });
});

describe('pct', () => {
  it('signs and rounds', () => {
    expect(pct(5.6, { sign: true })).toBe('+5.60%');
    expect(pct(-0.284)).toBe('−0.28%');
  });
});

describe('indicatorLabel', () => {
  it('turns engine indicator keys into readable labels', () => {
    expect(indicatorLabel('EMA_period=20')).toBe('EMA(20)');
    expect(indicatorLabel('BB_band=lower_period=20_std_dev=2')).toBe('BB lower(20, 2)');
    expect(indicatorLabel('MACD_fast_period=12_output=signal_signal_period=9_slow_period=26')).toBe('MACD signal(12, 9, 26)');
  });
});

describe('misc', () => {
  it('humanizes enum values and shortens timestamps', () => {
    expect(humanize('END_OF_DAY_EXIT')).toBe('End Of Day Exit');
    expect(shortTime('2026-08-11 15:25:00')).toBe('11/08 15:25');
  });
});
