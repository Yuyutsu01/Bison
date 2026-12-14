'use client';

import React, { useMemo } from 'react';
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ComposedChart, Line, Pie, PieChart, ReferenceLine,
  ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis,
} from 'recharts';
import type { Candle, EquityPointDTO, TradeDTO, TransactionCostBreakdownDTO } from '../lib/api';
import { inr, num, pct, shortTime } from '../lib/format';

const C = {
  equity: '#338ced',
  gain: '#00a888',
  loss: '#eb6263',
  grid: 'rgba(255,255,255,0.05)',
  axis: '#8b93ad',
  price: '#9aa4c4',
};

const axisProps = { stroke: 'transparent', tickLine: false, axisLine: false, tick: { fill: C.axis, fontSize: 11 } };

function TooltipBox({ title, rows }: { title: string; rows: { label: string; value: string; color?: string; marker?: string }[] }) {
  return (
    <div className="rounded-xl border border-white/10 bg-ink-850/95 px-3.5 py-2.5 shadow-2xl backdrop-blur">
      <div className="mb-1.5 text-[11px] font-medium text-slate-400">{title}</div>
      {rows.map((r) => (
        <div key={r.label} className="flex items-center justify-between gap-6 text-xs">
          <span className="flex items-center gap-1.5 text-slate-300">
            {r.color && <span className="inline-block h-2 w-2 rounded-full" style={{ background: r.color }} />}
            {r.marker && <span style={{ color: r.color }}>{r.marker}</span>}
            {r.label}
          </span>
          <span className="tabular font-semibold text-white">{r.value}</span>
        </div>
      ))}
    </div>
  );
}

/** Thin the series for rendering performance while keeping the first/last points. */
function thin<T>(arr: T[], max = 900): T[] {
  if (arr.length <= max) return arr;
  const step = Math.ceil(arr.length / max);
  return arr.filter((_, i) => i % step === 0 || i === arr.length - 1);
}

export function EquityChart({ data, initial }: { data: EquityPointDTO[]; initial: number }) {
  const points = useMemo(() => thin(data), [data]);
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={points} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <defs>
          <linearGradient id="eqFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={C.equity} stopOpacity={0.35} />
            <stop offset="100%" stopColor={C.equity} stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke={C.grid} vertical={false} />
        <XAxis dataKey="timestamp" {...axisProps} tickFormatter={(v) => shortTime(v).split(' ')[0]} minTickGap={48} />
        <YAxis {...axisProps} width={72} domain={['auto', 'auto']} tickFormatter={(v) => inr(v, { compact: true })} />
        <ReferenceLine y={initial} stroke="rgba(255,255,255,0.25)" strokeDasharray="4 4" />
        <Tooltip
          cursor={{ stroke: 'rgba(255,255,255,0.2)' }}
          content={({ active, payload }) =>
            active && payload?.length ? (
              <TooltipBox
                title={String(payload[0].payload.timestamp)}
                rows={[
                  { label: 'Equity', value: inr(payload[0].payload.equity), color: C.equity },
                  { label: 'Return', value: pct(((payload[0].payload.equity - initial) / initial) * 100, { sign: true }) },
                ]}
              />
            ) : null
          }
        />
        <Area type="monotone" dataKey="equity" stroke={C.equity} strokeWidth={2} fill="url(#eqFill)" animationDuration={1200} dot={false} activeDot={{ r: 4, strokeWidth: 2, stroke: '#0b1020' }} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function DrawdownChart({ data }: { data: EquityPointDTO[] }) {
  const points = useMemo(() => thin(data).map((p) => ({ ...p, dd: -p.drawdown_percent })), [data]);
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={points} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
        <defs>
          <linearGradient id="ddFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={C.loss} stopOpacity={0} />
            <stop offset="100%" stopColor={C.loss} stopOpacity={0.35} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke={C.grid} vertical={false} />
        <XAxis dataKey="timestamp" hide />
        <YAxis {...axisProps} width={72} tickFormatter={(v) => `${v}%`} domain={['dataMin', 0]} />
        <Tooltip
          cursor={{ stroke: 'rgba(255,255,255,0.2)' }}
          content={({ active, payload }) =>
            active && payload?.length ? (
              <TooltipBox title={String(payload[0].payload.timestamp)} rows={[{ label: 'Drawdown', value: pct(payload[0].payload.dd), color: C.loss }]} />
            ) : null
          }
        />
        <Area type="monotone" dataKey="dd" stroke={C.loss} strokeWidth={1.5} fill="url(#ddFill)" animationDuration={1200} dot={false} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

const Triangle = (up: boolean, color: string) =>
  function TriangleShape(props: any) {
    const { cx, cy } = props;
    if (cx == null || cy == null) return <g />;
    const s = 7;
    const d = up ? `M${cx},${cy - s} L${cx + s},${cy + s * 0.8} L${cx - s},${cy + s * 0.8} Z` : `M${cx},${cy + s} L${cx + s},${cy - s * 0.8} L${cx - s},${cy - s * 0.8} Z`;
    return <path d={d} fill={color} stroke="#0b1020" strokeWidth={2} />;
  };

export function PriceTradesChart({ candles, trades }: { candles: Candle[]; trades: TradeDTO[] }) {
  const data = useMemo(() => {
    const entries = new Map<string, TradeDTO>();
    const exits = new Map<string, TradeDTO>();
    trades.forEach((t) => {
      entries.set(t.entry_time, t);
      if (t.exit_time) exits.set(t.exit_time, t);
    });
    // Keep every bar that carries a marker; thin the rest.
    const keep = new Set<string>(Array.from(entries.keys()).concat(Array.from(exits.keys())));
    const step = Math.max(1, Math.ceil(candles.length / 900));
    return candles
      .filter((c, i) => keep.has(c.timestamp) || i % step === 0)
      .map((c) => ({
        timestamp: c.timestamp,
        close: c.close,
        entry: entries.has(c.timestamp) ? entries.get(c.timestamp)!.entry_price : null,
        exit: exits.has(c.timestamp) ? exits.get(c.timestamp)!.exit_price : null,
        trade: entries.get(c.timestamp) || exits.get(c.timestamp) || null,
      }));
  }, [candles, trades]);

  return (
    <ResponsiveContainer width="100%" height="100%">
      <ComposedChart data={data} margin={{ top: 12, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke={C.grid} vertical={false} />
        <XAxis dataKey="timestamp" {...axisProps} tickFormatter={(v) => shortTime(v).split(' ')[0]} minTickGap={48} />
        <YAxis {...axisProps} width={72} domain={['auto', 'auto']} tickFormatter={(v) => num(v, 0)} />
        <Tooltip
          cursor={{ stroke: 'rgba(255,255,255,0.2)' }}
          content={({ active, payload }) => {
            if (!active || !payload?.length) return null;
            const p = payload[0].payload;
            const rows = [{ label: 'Close', value: num(p.close), color: C.price }];
            if (p.entry != null) rows.push({ label: `Entry ${p.trade?.trade_identifier ?? ''}`, value: num(p.entry), color: C.gain, marker: '▲' } as any);
            if (p.exit != null) rows.push({ label: `Exit ${p.trade?.trade_identifier ?? ''}`, value: num(p.exit), color: C.loss, marker: '▼' } as any);
            return <TooltipBox title={p.timestamp} rows={rows} />;
          }}
        />
        <Line type="linear" dataKey="close" stroke={C.price} strokeWidth={1.5} dot={false} isAnimationActive={false} />
        <Scatter dataKey="entry" shape={Triangle(true, C.gain)} isAnimationActive={false} />
        <Scatter dataKey="exit" shape={Triangle(false, C.loss)} isAnimationActive={false} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

export function TradePnlBars({ trades, onSelect }: { trades: TradeDTO[]; onSelect?: (t: TradeDTO) => void }) {
  const data = trades.map((t) => ({ id: t.trade_identifier, pnl: t.net_pnl, trade: t }));
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke={C.grid} vertical={false} />
        <XAxis dataKey="id" {...axisProps} tickFormatter={(v) => String(v).replace('TRD_', '#').replace(/^#0+/, '#')} minTickGap={8} />
        <YAxis {...axisProps} width={72} tickFormatter={(v) => inr(v, { compact: true })} />
        <ReferenceLine y={0} stroke="rgba(255,255,255,0.25)" />
        <Tooltip
          cursor={{ fill: 'rgba(255,255,255,0.04)' }}
          content={({ active, payload }) =>
            active && payload?.length ? (
              <TooltipBox
                title={payload[0].payload.id}
                rows={[
                  { label: 'Net P&L', value: inr(payload[0].payload.pnl, { sign: true }), color: payload[0].payload.pnl >= 0 ? C.gain : C.loss },
                  { label: 'Exit', value: payload[0].payload.trade.exit_reason?.replace(/_/g, ' ').toLowerCase() || '—' },
                ]}
              />
            ) : null
          }
        />
        <Bar dataKey="pnl" radius={[4, 4, 4, 4]} maxBarSize={28} animationDuration={900} onClick={(d: any) => onSelect?.(d.trade)} className="cursor-pointer">
          {data.map((d) => (
            <Cell key={d.id} fill={d.pnl >= 0 ? C.gain : C.loss} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

const COST_SLICES: { key: keyof TransactionCostBreakdownDTO; label: string; color: string }[] = [
  { key: 'brokerage', label: 'Brokerage', color: '#338ced' },
  { key: 'stt', label: 'STT', color: '#e76624' },
  { key: 'exchange_charges', label: 'Exchange', color: '#00a888' },
  { key: 'gst', label: 'GST', color: '#d28e05' },
  { key: 'stamp_duty', label: 'Stamp duty', color: '#e24d8b' },
  { key: 'sebi_fees', label: 'SEBI', color: '#9887ef' },
];

export function CostBreakdown({ costs }: { costs: TransactionCostBreakdownDTO[] }) {
  const totals = COST_SLICES.map((s) => ({ ...s, value: costs.reduce((a, c) => a + (Number(c[s.key]) || 0), 0) }));
  const total = totals.reduce((a, s) => a + s.value, 0);
  const turnover = costs.reduce((a, c) => a + c.turnover, 0);

  if (!costs.length) return <div className="grid h-full place-items-center text-sm text-slate-500">No fills, no costs.</div>;

  return (
    <div className="grid items-center gap-6 sm:grid-cols-[180px_1fr] xl:grid-cols-1">
      <div className="relative mx-auto h-[180px] w-[180px]">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={totals.filter((t) => t.value > 0)} dataKey="value" nameKey="label" innerRadius={58} outerRadius={84} paddingAngle={2} stroke="#0b1020" strokeWidth={2} animationDuration={900}>
              {totals
                .filter((t) => t.value > 0)
                .map((t) => (
                  <Cell key={t.label} fill={t.color} />
                ))}
            </Pie>
            <Tooltip
              content={({ active, payload }) =>
                active && payload?.length ? (
                  <TooltipBox title="Cost component" rows={[{ label: String(payload[0].name), value: inr(Number(payload[0].value)), color: (payload[0].payload as any).color }]} />
                ) : null
              }
            />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 grid place-items-center text-center">
          <div>
            <div className="tabular text-lg font-bold text-white">{inr(total, { compact: true })}</div>
            <div className="text-[10px] uppercase tracking-widest text-slate-500">total</div>
          </div>
        </div>
      </div>
      <div className="space-y-2">
        {totals.map((t) => (
          <div key={t.label} className="flex items-center gap-3 text-sm">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: t.color }} />
            <span className="flex-1 truncate text-slate-300">{t.label}</span>
            <span className="tabular text-right text-white">{inr(t.value)}</span>
            <span className="tabular w-10 shrink-0 text-right text-xs text-slate-500">{total ? ((t.value / total) * 100).toFixed(0) : 0}%</span>
          </div>
        ))}
        <div className="mt-3 flex justify-between border-t border-white/[0.06] pt-3 text-xs text-slate-400">
          <span>Turnover {inr(turnover, { compact: true })}</span>
          <span>{turnover ? ((total / turnover) * 10000).toFixed(2) : '0'} bps of turnover</span>
        </div>
      </div>
    </div>
  );
}

/** Tiny decorative sparkline for KPI tiles. */
export function Sparkline({ values, color = C.equity }: { values: number[]; color?: string }) {
  const data = values.map((v, i) => ({ i, v }));
  if (data.length < 2) return null;
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 2, right: 0, left: 0, bottom: 2 }}>
        <defs>
          <linearGradient id={`spark-${color.slice(1)}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity={0.4} />
            <stop offset="100%" stopColor={color} stopOpacity={0} />
          </linearGradient>
        </defs>
        <YAxis hide domain={['dataMin', 'dataMax']} />
        <Area type="monotone" dataKey="v" stroke={color} strokeWidth={1.5} fill={`url(#spark-${color.slice(1)})`} dot={false} isAnimationActive />
      </AreaChart>
    </ResponsiveContainer>
  );
}
