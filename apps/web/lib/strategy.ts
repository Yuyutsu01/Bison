import type { Condition, Operand, StrategyDSL } from './api';

export interface IndicatorSpec {
  name: string;
  label: string;
  params: { key: string; label: string; default: number; step?: number }[];
  selector?: { key: string; options: string[]; default: string };
}

export const INDICATORS: IndicatorSpec[] = [
  { name: 'EMA', label: 'EMA', params: [{ key: 'period', label: 'Period', default: 20 }] },
  { name: 'SMA', label: 'SMA', params: [{ key: 'period', label: 'Period', default: 20 }] },
  { name: 'RSI', label: 'RSI', params: [{ key: 'period', label: 'Period', default: 14 }] },
  { name: 'ATR', label: 'ATR', params: [{ key: 'period', label: 'Period', default: 14 }] },
  {
    name: 'MACD',
    label: 'MACD',
    params: [
      { key: 'fast_period', label: 'Fast', default: 12 },
      { key: 'slow_period', label: 'Slow', default: 26 },
      { key: 'signal_period', label: 'Signal', default: 9 },
    ],
    selector: { key: 'output', options: ['macd', 'signal', 'histogram'], default: 'macd' },
  },
  {
    name: 'BB',
    label: 'Bollinger',
    params: [
      { key: 'period', label: 'Period', default: 20 },
      { key: 'std_dev', label: 'σ', default: 2, step: 0.5 },
    ],
    selector: { key: 'band', options: ['upper', 'middle', 'lower'], default: 'middle' },
  },
];

export const OPERATORS: { value: string; label: string; symbol: string }[] = [
  { value: 'CROSS_ABOVE', label: 'crosses above', symbol: '↗' },
  { value: 'CROSS_BELOW', label: 'crosses below', symbol: '↘' },
  { value: 'GREATER_THAN', label: 'is above', symbol: '>' },
  { value: 'LESS_THAN', label: 'is below', symbol: '<' },
  { value: 'GREATER_THAN_EQUAL', label: 'is at or above', symbol: '≥' },
  { value: 'LESS_THAN_EQUAL', label: 'is at or below', symbol: '≤' },
];

export const PRICE_FIELDS = ['close', 'open', 'high', 'low'];
export const TIMEFRAMES = [
  { value: '5m', label: '5 min' },
  { value: '15m', label: '15 min' },
  { value: '1h', label: '1 hour' },
  { value: '1d', label: 'Daily' },
];

export function defaultIndicator(name: string): Operand {
  const spec = INDICATORS.find((i) => i.name === name) || INDICATORS[0];
  const parameters: Record<string, number | string> = {};
  spec.params.forEach((p) => (parameters[p.key] = p.default));
  if (spec.selector) parameters[spec.selector.key] = spec.selector.default;
  return { type: 'indicator', name: spec.name, parameters };
}

export function defaultOperand(type: Operand['type']): Operand {
  if (type === 'price') return { type: 'price', field: 'close' };
  if (type === 'constant') return { type: 'constant', value: 50 };
  return defaultIndicator('EMA');
}

export function describeOperand(o: Operand): string {
  if (o.type === 'price') return `${o.field?.toUpperCase()} price`;
  if (o.type === 'constant') return String(o.value);
  const spec = INDICATORS.find((i) => i.name === o.name);
  const p = o.parameters || {};
  const nums = spec ? spec.params.map((x) => p[x.key]).join(', ') : '';
  const sel = spec?.selector ? ` ${p[spec.selector.key]}` : '';
  return `${o.name}${sel}(${nums})`;
}

export function describeCondition(c: Condition): string {
  const op = OPERATORS.find((o) => o.value === c.operator)?.label || c.operator;
  return `${describeOperand(c.left)} ${op} ${describeOperand(c.right)}`;
}

const ema = (p: number) => defaultIndicatorWith('EMA', { period: p });
function defaultIndicatorWith(name: string, overrides: Record<string, number | string>): Operand {
  const base = defaultIndicator(name);
  return { ...base, parameters: { ...base.parameters, ...overrides } };
}

export function blankStrategy(): StrategyDSL {
  return TEMPLATES[0].build();
}

export interface Template {
  id: string;
  name: string;
  tagline: string;
  accent: string;
  build: () => StrategyDSL;
}

const base = (name: string, description: string): Omit<StrategyDSL, 'entry' | 'exit'> => ({
  name,
  description,
  instrument: { symbol: 'NIFTY', exchange: 'NSE', timeframe: '5m' },
  risk: { stop_loss_percent: 1, target_percent: 2, trailing_stop_percent: null, max_holding_bars: null, end_of_day_exit: true },
  position_sizing: { type: 'FIXED_QUANTITY', value: 50 },
});

export const TEMPLATES: Template[] = [
  {
    id: 'ema-cross',
    name: 'EMA Trend Crossover',
    tagline: 'Fast EMA crosses above slow EMA with RSI confirmation',
    accent: 'from-brand-500 to-sky-400',
    build: () => ({
      ...base('NIFTY EMA 20/50 Trend', 'Trend following crossover with RSI momentum filter.'),
      entry: {
        operator: 'AND',
        conditions: [
          { left: ema(20), operator: 'CROSS_ABOVE', right: ema(50) },
          { left: defaultIndicatorWith('RSI', { period: 14 }), operator: 'GREATER_THAN', right: { type: 'constant', value: 50 } },
        ],
      },
      exit: { operator: 'OR', conditions: [{ left: ema(20), operator: 'CROSS_BELOW', right: ema(50) }] },
    }),
  },
  {
    id: 'rsi-revert',
    name: 'RSI Mean Reversion',
    tagline: 'Buy oversold dips, sell when momentum normalises',
    accent: 'from-teal-400 to-emerald-500',
    build: () => ({
      ...base('RSI Oversold Bounce', 'Mean reversion on short-term oversold readings.'),
      entry: { operator: 'AND', conditions: [{ left: defaultIndicatorWith('RSI', { period: 14 }), operator: 'CROSS_ABOVE', right: { type: 'constant', value: 30 } }] },
      exit: { operator: 'OR', conditions: [{ left: defaultIndicatorWith('RSI', { period: 14 }), operator: 'GREATER_THAN', right: { type: 'constant', value: 60 } }] },
    }),
  },
  {
    id: 'bb-breakout',
    name: 'Bollinger Breakout',
    tagline: 'Close breaks the upper band; exit back at the mean',
    accent: 'from-fuchsia-500 to-pink-400',
    build: () => ({
      ...base('Bollinger Upper-Band Breakout', 'Volatility expansion breakout.'),
      entry: { operator: 'AND', conditions: [{ left: { type: 'price', field: 'close' }, operator: 'CROSS_ABOVE', right: defaultIndicatorWith('BB', { band: 'upper' }) }] },
      exit: { operator: 'OR', conditions: [{ left: { type: 'price', field: 'close' }, operator: 'CROSS_BELOW', right: defaultIndicatorWith('BB', { band: 'middle' }) }] },
    }),
  },
  {
    id: 'macd-momentum',
    name: 'MACD Momentum',
    tagline: 'MACD line crosses its signal above the zero line',
    accent: 'from-amber-400 to-orange-500',
    build: () => ({
      ...base('MACD Signal Cross', 'Momentum continuation using MACD/signal crossovers.'),
      entry: {
        operator: 'AND',
        conditions: [
          { left: defaultIndicatorWith('MACD', { output: 'macd' }), operator: 'CROSS_ABOVE', right: defaultIndicatorWith('MACD', { output: 'signal' }) },
          { left: defaultIndicatorWith('MACD', { output: 'macd' }), operator: 'GREATER_THAN', right: { type: 'constant', value: 0 } },
        ],
      },
      exit: { operator: 'OR', conditions: [{ left: defaultIndicatorWith('MACD', { output: 'macd' }), operator: 'CROSS_BELOW', right: defaultIndicatorWith('MACD', { output: 'signal' }) }] },
    }),
  },
];

/** Normalises a DSL loaded from the API so optional risk fields are explicit nulls. */
export function normaliseDSL(dsl: StrategyDSL): StrategyDSL {
  return {
    ...dsl,
    description: dsl.description ?? '',
    exit: dsl.exit || { operator: 'OR', conditions: [] },
    risk: {
      stop_loss_percent: dsl.risk?.stop_loss_percent ?? null,
      target_percent: dsl.risk?.target_percent ?? null,
      trailing_stop_percent: dsl.risk?.trailing_stop_percent ?? null,
      max_holding_bars: dsl.risk?.max_holding_bars ?? null,
      end_of_day_exit: dsl.risk?.end_of_day_exit ?? true,
    },
  };
}
