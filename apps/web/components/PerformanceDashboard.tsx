'use client';

import React, { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { motion } from 'framer-motion';
import {
  Activity, AlertOctagon, ArrowDownRight, ArrowLeft, ArrowUpRight, Award, BarChart3, CandlestickChart, Copy, Cpu, Download, Gauge,
  Percent, Receipt, RefreshCw, Scale, ShieldAlert, Target, Trash2, TrendingDown, X,
} from 'lucide-react';
import {
  api, apiError, BacktestDetailDTO, BacktestStatusDTO, Candle, ExecutionDTO, isActiveStatus, OrderDTO, RiskEventDTO, TradeDTO,
  TransactionCostBreakdownDTO,
} from '../lib/api';
import { cn, humanize, indicatorLabel, inr, num, pct, shortTime } from '../lib/format';
import { AnimatedNumber, Button, Card, Modal, PageTransition, Pill, ProgressRing, SectionTitle, Skeleton, StatusBadge, Tabs, useToast } from './ui';
import { CostBreakdown, DrawdownChart, EquityChart, PriceTradesChart, TradePnlBars } from './Charts';
import RunBacktestModal from './RunBacktestModal';

export default function BacktestView({ id }: { id: string }) {
  const [status, setStatus] = useState<BacktestStatusDTO | null>(null);
  const [data, setData] = useState<BacktestDetailDTO | null>(null);
  const [error, setError] = useState('');

  // Poll the lightweight status endpoint until terminal, then load full results.
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let cancelled = false;
    const tick = async () => {
      try {
        const st = await api.backtestStatus(id);
        if (cancelled) return;
        setStatus(st);
        if (isActiveStatus(st.status)) {
          timer = setTimeout(tick, 800);
        } else {
          const detail = await api.backtest(id);
          if (!cancelled) setData(detail);
        }
      } catch (err) {
        if (!cancelled) setError(apiError(err, 'Failed to load backtest.'));
      }
    };
    tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [id]);

  if (error) {
    return (
      <Card className="mx-auto max-w-lg p-8 text-center">
        <AlertOctagon className="mx-auto mb-3 h-10 w-10 text-rose-300" />
        <h2 className="text-lg font-semibold text-white">Backtest unavailable</h2>
        <p className="mt-1 text-sm text-slate-400">{error}</p>
        <Link href="/backtests" className="mt-5 inline-block text-sm font-semibold text-brand-300">
          ← All backtests
        </Link>
      </Card>
    );
  }

  if (!status || (!data && !isActiveStatus(status.status))) return <DashboardSkeleton />;
  if (isActiveStatus(status.status)) return <RunningView status={status} />;
  return <ResultsView data={data!} />;
}

function DashboardSkeleton() {
  return (
    <div className="space-y-6">
      <Skeleton className="h-28" />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-6">
        {Array.from({ length: 6 }).map((_, i) => (
          <Skeleton key={i} className="h-28" />
        ))}
      </div>
      <Skeleton className="h-96" />
    </div>
  );
}

const STAGES = ['Loading market data', 'Pre-computing indicators', 'Simulating bar-by-bar', 'Applying statutory costs', 'Persisting results'];

function RunningView({ status }: { status: BacktestStatusDTO }) {
  const toast = useToast();
  const [cancelling, setCancelling] = useState(false);
  const stageIdx = Math.min(STAGES.length - 1, Math.floor((status.progress / 100) * (STAGES.length - 1)) + (status.progress > 0 ? 1 : 0));

  const cancel = async () => {
    setCancelling(true);
    try {
      await api.cancelBacktest(status.id);
      toast('info', 'Cancellation requested', 'The engine stops at the next checkpoint.');
    } catch (err) {
      toast('error', 'Could not cancel', apiError(err));
      setCancelling(false);
    }
  };

  return (
    <PageTransition>
      <Card className="gradient-border mx-auto max-w-2xl p-10 text-center" spotlight={false}>
        <div className="relative mx-auto mb-6 w-fit">
          <div className="absolute inset-0 animate-spin-slow rounded-full bg-[conic-gradient(from_0deg,transparent,rgba(129,140,248,0.35),transparent_40%)] blur-xl" />
          <ProgressRing value={status.progress} size={168} />
        </div>
        <div className="mb-2 flex justify-center">
          <StatusBadge status={status.status} />
        </div>
        <h2 className="text-2xl font-bold text-white">Simulation in progress</h2>
        <p className="mt-1 text-sm text-slate-400">
          <span className="tabular">{status.processed_bars.toLocaleString('en-IN')}</span> / <span className="tabular">{(status.total_bars || 0).toLocaleString('en-IN')}</span> bars processed
        </p>
        <div className="mx-auto mt-8 max-w-sm space-y-2.5 text-left">
          {STAGES.map((s, i) => (
            <motion.div key={s} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.08 }} className="flex items-center gap-3 text-sm">
              <span className={cn('grid h-5 w-5 place-items-center rounded-full border text-[10px]', i < stageIdx ? 'border-emerald-400/50 bg-emerald-500/20 text-emerald-300' : i === stageIdx ? 'border-brand-400/60 text-brand-300' : 'border-white/10 text-slate-600')}>
                {i < stageIdx ? '✓' : i === stageIdx ? <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-brand-300" /> : ''}
              </span>
              <span className={i <= stageIdx ? 'text-slate-200' : 'text-slate-500'}>{s}</span>
            </motion.div>
          ))}
        </div>
        {status.status !== 'CANCELLING' && (
          <Button variant="danger" className="mt-8" onClick={cancel} loading={cancelling} icon={<X className="h-4 w-4" />}>
            Cancel backtest
          </Button>
        )}
      </Card>
    </PageTransition>
  );
}

function computeStats(trades: TradeDTO[]) {
  const wins = trades.filter((t) => t.net_pnl > 0);
  const losses = trades.filter((t) => t.net_pnl <= 0);
  const sum = (xs: TradeDTO[]) => xs.reduce((a, t) => a + t.net_pnl, 0);
  const avgWin = wins.length ? sum(wins) / wins.length : 0;
  const avgLoss = losses.length ? sum(losses) / losses.length : 0;
  const best = trades.reduce<TradeDTO | null>((b, t) => (!b || t.net_pnl > b.net_pnl ? t : b), null);
  const worst = trades.reduce<TradeDTO | null>((b, t) => (!b || t.net_pnl < b.net_pnl ? t : b), null);
  const expectancy = trades.length ? sum(trades) / trades.length : 0;
  const costs = trades.reduce((a, t) => a + t.total_costs, 0);
  const gross = trades.reduce((a, t) => a + t.gross_pnl, 0);
  let maxConsecLoss = 0;
  let run = 0;
  trades.forEach((t) => {
    run = t.net_pnl <= 0 ? run + 1 : 0;
    maxConsecLoss = Math.max(maxConsecLoss, run);
  });
  const reasons: Record<string, number> = {};
  trades.forEach((t) => (reasons[t.exit_reason || 'OPEN'] = (reasons[t.exit_reason || 'OPEN'] || 0) + 1));
  return { wins: wins.length, losses: losses.length, avgWin, avgLoss, best, worst, expectancy, costs, gross, maxConsecLoss, reasons };
}

function ResultsView({ data }: { data: BacktestDetailDTO }) {
  const router = useRouter();
  const toast = useToast();
  const [tab, setTab] = useState<'trades' | 'orders' | 'executions' | 'risk' | 'meta'>('trades');
  const [selected, setSelected] = useState<TradeDTO | null>(null);
  const [candles, setCandles] = useState<Candle[] | null>(null);
  const [costs, setCosts] = useState<TransactionCostBreakdownDTO[] | null>(null);
  const [orders, setOrders] = useState<OrderDTO[] | null>(null);
  const [executions, setExecutions] = useState<ExecutionDTO[] | null>(null);
  const [risk, setRisk] = useState<RiskEventDTO[] | null>(null);
  const [rerunOpen, setRerunOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const completed = data.status === 'COMPLETED';
  const stats = useMemo(() => computeStats(data.trades), [data.trades]);
  const returnPct = data.final_capital != null ? ((data.final_capital - data.initial_capital) / data.initial_capital) * 100 : 0;
  const pnl = data.total_net_pnl ?? 0;
  const totalCosts = data.total_transaction_costs ?? stats.costs;

  useEffect(() => {
    if (!completed) return;
    api.backtestCosts(data.id).then(setCosts).catch(() => setCosts([]));
    api.backtestOrders(data.id).then(setOrders).catch(() => setOrders([]));
    api.backtestExecutions(data.id).then(setExecutions).catch(() => setExecutions([]));
    api.backtestRiskEvents(data.id).then(setRisk).catch(() => setRisk([]));
    if (data.symbol) api.candles(data.symbol, data.timeframe || '5m').then(setCandles).catch(() => setCandles([]));
  }, [completed, data.id, data.symbol, data.timeframe]);

  const exportCsv = async () => {
    try {
      await api.downloadTradesCsv(data.id);
      toast('success', 'Trades exported', 'CSV downloaded.');
    } catch (err) {
      toast('error', 'Export failed', apiError(err));
    }
  };

  const remove = async () => {
    try {
      await api.deleteBacktest(data.id);
      toast('success', 'Backtest deleted');
      router.push('/backtests');
    } catch (err) {
      toast('error', 'Delete failed', apiError(err));
    }
  };

  const pf = data.profit_factor ?? 0;
  const pfLabel = stats.losses === 0 && stats.wins > 0 ? '∞' : num(pf);

  const kpis = [
    {
      label: 'Net P&L',
      icon: pnl >= 0 ? ArrowUpRight : ArrowDownRight,
      value: <AnimatedNumber value={pnl} format={(v) => inr(v, { sign: true })} />,
      sub: `${pct(returnPct, { sign: true })} on ${inr(data.initial_capital, { compact: true })}`,
      tone: pnl >= 0 ? 'text-teal-300' : 'text-rose-300',
      glow: pnl >= 0 ? 'from-teal-500/20' : 'from-rose-500/20',
    },
    {
      label: 'Win rate',
      icon: Target,
      value: <AnimatedNumber value={data.win_rate ?? 0} format={(v) => `${v.toFixed(1)}%`} />,
      sub: `${stats.wins} W · ${stats.losses} L of ${data.total_trades}`,
      tone: 'text-white',
      glow: 'from-sky-500/20',
    },
    {
      label: 'Sharpe',
      icon: Award,
      value: <AnimatedNumber value={data.sharpe_ratio ?? 0} format={(v) => v.toFixed(2)} />,
      sub: 'annualised, per-bar returns',
      tone: (data.sharpe_ratio ?? 0) >= 1 ? 'text-teal-300' : 'text-white',
      glow: 'from-amber-500/20',
    },
    {
      label: 'Max drawdown',
      icon: TrendingDown,
      value: <AnimatedNumber value={data.max_drawdown_percent ?? 0} format={(v) => `−${v.toFixed(2)}%`} />,
      sub: 'peak-to-trough equity',
      tone: 'text-rose-300',
      glow: 'from-rose-500/20',
    },
    {
      label: 'Profit factor',
      icon: Scale,
      value: pfLabel === '∞' ? <span>∞</span> : <AnimatedNumber value={pf} format={(v) => v.toFixed(2)} />,
      sub: 'gross wins / gross losses',
      tone: pf >= 1 ? 'text-teal-300' : 'text-white',
      glow: 'from-violet-500/20',
    },
    {
      label: 'Costs paid',
      icon: Receipt,
      value: <AnimatedNumber value={totalCosts} format={(v) => inr(v)} />,
      sub: data.total_trades ? `${inr(totalCosts / data.total_trades)} avg per round trip` : 'all fills',
      tone: 'text-amber-200',
      glow: 'from-orange-500/20',
    },
  ];

  return (
    <PageTransition>
      <div className="space-y-6">
        {/* Header */}
        <Card className="p-6" spotlight={false}>
          <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
            <div className="space-y-2">
              <Link href="/backtests" className="inline-flex items-center gap-1 text-xs text-slate-400 transition hover:text-white">
                <ArrowLeft className="h-3.5 w-3.5" /> All backtests
              </Link>
              <div className="flex flex-wrap items-center gap-3">
                <h1 className="text-2xl font-bold text-white">{data.strategy_name}</h1>
                <StatusBadge status={data.status} />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {data.symbol && <Pill>{data.symbol}</Pill>}
                {data.timeframe && <Pill>{data.timeframe}</Pill>}
                {data.data && (
                  <>
                    <Pill>{data.data.range_start} → {data.data.range_end}</Pill>
                    <Pill>{data.data.data_source} · {data.data.is_adjusted || data.data.adjustment_applied ? 'adjusted' : 'raw'}</Pill>
                    {data.data.missing_candles > 0 && <Pill>{data.data.missing_candles} missing bars</Pill>}
                  </>
                )}
                <Pill>slippage {data.slippage_type === 'PERCENTAGE' ? `${((data.slippage_value ?? 0) * 100).toFixed(2)}%` : data.slippage_type === 'FIXED_POINTS' ? `${data.slippage_value} pts` : 'none'}</Pill>
                {data.run_identity && (
                  <button
                    onClick={() => {
                      navigator.clipboard?.writeText(data.run_identity!);
                      toast('info', 'Run identity copied');
                    }}
                    className="inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-[11px] text-slate-400 transition hover:text-white"
                    title="Deterministic SHA-256 run identity"
                  >
                    <Copy className="h-3 w-3" /> {data.run_identity.slice(0, 12)}
                  </button>
                )}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="secondary" onClick={() => router.push(`/builder?id=${data.strategy_id}`)} icon={<Cpu className="h-4 w-4" />}>
                Edit strategy
              </Button>
              <Button variant="secondary" onClick={() => setRerunOpen(true)} icon={<RefreshCw className="h-4 w-4" />}>
                Re-run
              </Button>
              {completed && (
                <Button variant="secondary" onClick={exportCsv} icon={<Download className="h-4 w-4" />}>
                  CSV
                </Button>
              )}
              <Button variant="ghost" onClick={() => setConfirmDelete(true)} aria-label="Delete backtest" icon={<Trash2 className="h-4 w-4" />} />
            </div>
          </div>
          {data.error_message && data.status !== 'COMPLETED' && (
            <div className={cn('mt-5 rounded-xl border p-4 text-sm', data.status === 'CANCELLED' ? 'border-white/10 bg-white/[0.03] text-slate-300' : 'border-rose-400/25 bg-rose-500/10 text-rose-200')}>
              <span className="font-mono text-xs font-bold">{data.error_code}</span> · {data.error_message}
            </div>
          )}
        </Card>

        {completed && (
          <>
            {/* KPI tiles */}
            <motion.div className="grid grid-cols-2 gap-4 lg:grid-cols-3 xl:grid-cols-6" initial="hidden" animate="show" variants={{ hidden: {}, show: { transition: { staggerChildren: 0.06 } } }}>
              {kpis.map((k) => {
                const Icon = k.icon;
                return (
                  <motion.div key={k.label} variants={{ hidden: { opacity: 0, y: 14 }, show: { opacity: 1, y: 0 } }}>
                    <Card hover className="h-full p-5">
                      <div className={cn('pointer-events-none absolute -right-10 -top-10 h-28 w-28 rounded-full bg-gradient-to-br to-transparent blur-2xl', k.glow)} />
                      <div className="flex items-center justify-between">
                        <span className="label">{k.label}</span>
                        <Icon className="h-4 w-4 text-slate-500" />
                      </div>
                      <div className={cn('mt-3 whitespace-nowrap text-2xl font-bold xl:text-[1.35rem] 2xl:text-2xl', k.tone)}>{k.value}</div>
                      <div className="mt-1 text-[11px] text-slate-500">{k.sub}</div>
                    </Card>
                  </motion.div>
                );
              })}
            </motion.div>

            {/* Equity + drawdown */}
            <Card className="p-6">
              <SectionTitle
                icon={<Activity className="h-4 w-4" />}
                title="Equity curve"
                subtitle="Mark-to-market portfolio value per bar · dashed line = starting capital"
                action={
                  <div className="text-right">
                    <div className="label">Final equity</div>
                    <div className="tabular text-lg font-bold text-white">{inr(data.final_capital)}</div>
                  </div>
                }
              />
              <div className="h-72">{data.equity_curve?.length ? <EquityChart data={data.equity_curve} initial={data.initial_capital} /> : null}</div>
              <div className="mt-4 border-t border-white/[0.06] pt-4">
                <div className="label mb-2">Drawdown</div>
                <div className="h-28">{data.equity_curve?.length ? <DrawdownChart data={data.equity_curve} /> : null}</div>
              </div>
            </Card>

            {/* Price chart with markers */}
            <Card className="p-6">
              <SectionTitle
                icon={<CandlestickChart className="h-4 w-4" />}
                title={`${data.symbol ?? ''} price & executions`}
                subtitle="Closing price · ▲ entry fill · ▼ exit fill"
                action={
                  <div className="flex items-center gap-4 text-xs text-slate-400">
                    <span className="flex items-center gap-1.5"><span className="text-viz-gain">▲</span> Entry</span>
                    <span className="flex items-center gap-1.5"><span className="text-viz-loss">▼</span> Exit</span>
                  </div>
                }
              />
              <div className="h-80">{candles ? <PriceTradesChart candles={candles} trades={data.trades} /> : <Skeleton className="h-full" />}</div>
            </Card>

            <div className="grid gap-6 xl:grid-cols-5">
              <Card className="p-6 xl:col-span-3">
                <SectionTitle icon={<BarChart3 className="h-4 w-4" />} title="P&L per trade" subtitle="Net of all costs · click a bar to inspect" />
                <div className="h-64">
                  {data.trades.length ? <TradePnlBars trades={data.trades} onSelect={setSelected} /> : <div className="grid h-full place-items-center text-sm text-slate-500">No trades were taken.</div>}
                </div>
                <div className="mt-5 grid grid-cols-2 gap-3 border-t border-white/[0.06] pt-5 sm:grid-cols-4">
                  <Stat label="Avg win" value={inr(stats.avgWin, { sign: true })} />
                  <Stat label="Avg loss" value={inr(stats.avgLoss, { sign: true })} />
                  <Stat label="Expectancy / trade" value={inr(stats.expectancy, { sign: true })} />
                  <Stat label="Max losing streak" value={String(stats.maxConsecLoss)} />
                </div>
              </Card>
              <Card className="p-6 xl:col-span-2">
                <SectionTitle icon={<Percent className="h-4 w-4" />} title="Where the costs went" subtitle="Indian statutory & broker charges" />
                {costs ? <CostBreakdown costs={costs} /> : <Skeleton className="h-44" />}
              </Card>
            </div>

            {/* Exit reasons */}
            {data.trades.length > 0 && (
              <Card className="p-6">
                <SectionTitle icon={<ShieldAlert className="h-4 w-4" />} title="How positions closed" />
                <div className="space-y-2.5">
                  {Object.entries(stats.reasons)
                    .sort((a, b) => b[1] - a[1])
                    .map(([reason, count], i) => (
                      <div key={reason} className="flex items-center gap-4 text-sm">
                        <span className="w-56 shrink-0 truncate text-slate-300">{humanize(reason)}</span>
                        <div className="h-2 flex-1 overflow-hidden rounded-full bg-white/[0.05]">
                          <motion.div
                            className="h-full rounded-full bg-gradient-to-r from-brand-500 to-teal-400"
                            initial={{ width: 0 }}
                            whileInView={{ width: `${(count / data.trades.length) * 100}%` }}
                            viewport={{ once: true }}
                            transition={{ duration: 0.8, delay: i * 0.08, ease: 'easeOut' }}
                          />
                        </div>
                        <span className="tabular w-16 text-right text-slate-400">
                          {count} · {Math.round((count / data.trades.length) * 100)}%
                        </span>
                      </div>
                    ))}
                </div>
              </Card>
            )}

            {/* Ledgers */}
            <Card className="p-6">
              <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
                <Tabs
                  layoutId="ledger-tab"
                  value={tab}
                  onChange={setTab}
                  tabs={[
                    { id: 'trades', label: 'Trades', count: data.trades.length },
                    { id: 'orders', label: 'Orders', count: orders?.length },
                    { id: 'executions', label: 'Fills', count: executions?.length },
                    { id: 'risk', label: 'Risk events', count: risk?.length },
                    { id: 'meta', label: 'Run info' },
                  ]}
                />
              </div>
              <motion.div key={tab} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }}>
                {tab === 'trades' && <TradesTable trades={data.trades} onSelect={setSelected} />}
                {tab === 'orders' && <OrdersTable orders={orders} />}
                {tab === 'executions' && <ExecutionsTable executions={executions} />}
                {tab === 'risk' && <RiskTable events={risk} />}
                {tab === 'meta' && <RunMeta data={data} />}
              </motion.div>
            </Card>
          </>
        )}
      </div>

      <TradeInspector trade={selected} onClose={() => setSelected(null)} />
      <RunBacktestModal open={rerunOpen} onClose={() => setRerunOpen(false)} strategyId={data.strategy_id} strategyName={data.strategy_name} />
      <Modal open={confirmDelete} onClose={() => setConfirmDelete(false)} title="Delete this backtest?" subtitle="Trades, fills, costs and equity history will be removed.">
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmDelete(false)}>
            Keep it
          </Button>
          <Button variant="danger" onClick={remove} icon={<Trash2 className="h-4 w-4" />}>
            Delete
          </Button>
        </div>
      </Modal>
    </PageTransition>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="label">{label}</div>
      <div className="tabular mt-1 text-sm font-semibold text-white">{value}</div>
    </div>
  );
}

function Table({ head, children, empty }: { head: string[]; children: React.ReactNode; empty?: boolean }) {
  return (
    <div className="max-h-[520px] overflow-auto rounded-xl border border-white/[0.06]">
      <table className="w-full text-left text-sm">
        <thead className="sticky top-0 z-10 bg-ink-850/95 backdrop-blur">
          <tr>
            {head.map((h) => (
              <th key={h} className="whitespace-nowrap px-4 py-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-white/[0.04]">{children}</tbody>
      </table>
      {empty && <div className="py-10 text-center text-sm text-slate-500">Nothing to show.</div>}
    </div>
  );
}

function PnlText({ v }: { v: number }) {
  return <span className={cn('tabular font-semibold', v >= 0 ? 'text-teal-300' : 'text-rose-300')}>{inr(v, { sign: true })}</span>;
}

function TradesTable({ trades, onSelect }: { trades: TradeDTO[]; onSelect: (t: TradeDTO) => void }) {
  return (
    <Table head={['Trade', 'Entry', 'Entry ₹', 'Exit', 'Exit ₹', 'Qty', 'Gross', 'Costs', 'Net', 'Closed by']} empty={!trades.length}>
      {trades.map((t, i) => (
        <motion.tr
          key={t.id}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: Math.min(i * 0.015, 0.4) }}
          onClick={() => onSelect(t)}
          className="cursor-pointer transition-colors hover:bg-white/[0.03]"
        >
          <td className="px-4 py-3 font-mono text-xs font-semibold text-brand-300">{t.trade_identifier}</td>
          <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-400">{shortTime(t.entry_time)}</td>
          <td className="tabular px-4 py-3 text-slate-200">{num(t.entry_price)}</td>
          <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-400">{shortTime(t.exit_time)}</td>
          <td className="tabular px-4 py-3 text-slate-200">{t.exit_price != null ? num(t.exit_price) : '—'}</td>
          <td className="tabular px-4 py-3 text-slate-300">{t.quantity}</td>
          <td className="tabular px-4 py-3 text-slate-300">{inr(t.gross_pnl, { sign: true })}</td>
          <td className="tabular px-4 py-3 text-amber-200/80">{inr(t.total_costs)}</td>
          <td className="px-4 py-3">
            <PnlText v={t.net_pnl} />
          </td>
          <td className="px-4 py-3 text-xs text-slate-400">{humanize(t.exit_reason)}</td>
        </motion.tr>
      ))}
    </Table>
  );
}

function OrdersTable({ orders }: { orders: OrderDTO[] | null }) {
  if (!orders) return <Skeleton className="h-40" />;
  return (
    <Table head={['Order', 'Signal bar', 'Eligible at', 'Side', 'Qty', 'Status', 'Policy']} empty={!orders.length}>
      {orders.map((o) => (
        <tr key={o.id} className="hover:bg-white/[0.03]">
          <td className="px-4 py-3 font-mono text-xs text-slate-300">{o.id.slice(0, 14)}</td>
          <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-400">{shortTime(o.created_at)}</td>
          <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-400">{shortTime(o.eligible_at)}</td>
          <td className={cn('px-4 py-3 text-xs font-bold', o.side === 'BUY' ? 'text-teal-300' : 'text-rose-300')}>{o.side === 'BUY' ? '▲ BUY' : '▼ SELL'}</td>
          <td className="tabular px-4 py-3">{o.quantity}</td>
          <td className="px-4 py-3 text-xs text-slate-300">{o.status}</td>
          <td className="px-4 py-3 font-mono text-[11px] text-slate-500">{o.execution_policy}</td>
        </tr>
      ))}
    </Table>
  );
}

function ExecutionsTable({ executions }: { executions: ExecutionDTO[] | null }) {
  if (!executions) return <Skeleton className="h-40" />;
  return (
    <Table head={['Time', 'Side', 'Qty', 'Reference ₹', 'Fill ₹', 'Slippage']} empty={!executions.length}>
      {executions.map((e) => (
        <tr key={e.id} className="hover:bg-white/[0.03]">
          <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-400">{shortTime(e.timestamp)}</td>
          <td className={cn('px-4 py-3 text-xs font-bold', e.side === 'BUY' ? 'text-teal-300' : 'text-rose-300')}>{e.side === 'BUY' ? '▲ BUY' : '▼ SELL'}</td>
          <td className="tabular px-4 py-3">{e.quantity}</td>
          <td className="tabular px-4 py-3 text-slate-300">{num(e.reference_price)}</td>
          <td className="tabular px-4 py-3 text-white">{num(e.execution_price)}</td>
          <td className="tabular px-4 py-3 text-amber-200/80">{num(e.slippage)}</td>
        </tr>
      ))}
    </Table>
  );
}

function RiskTable({ events }: { events: RiskEventDTO[] | null }) {
  if (!events) return <Skeleton className="h-40" />;
  return (
    <Table head={['Time', 'Event', 'Trigger ₹', 'Reason']} empty={!events.length}>
      {events.map((e) => (
        <tr key={e.id} className="hover:bg-white/[0.03]">
          <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-400">{shortTime(e.timestamp)}</td>
          <td className="px-4 py-3">
            <span className="rounded-md border border-amber-400/20 bg-amber-500/10 px-2 py-0.5 text-[11px] font-semibold text-amber-200">{humanize(e.event_type)}</span>
          </td>
          <td className="tabular px-4 py-3 text-slate-200">{num(e.trigger_price)}</td>
          <td className="px-4 py-3 text-xs text-slate-400">{humanize(e.reason)}</td>
        </tr>
      ))}
    </Table>
  );
}

function RunMeta({ data }: { data: BacktestDetailDTO }) {
  const m = data.execution_metrics || {};
  const rows: [string, string][] = [
    ['Run identity (SHA-256)', data.run_identity || '—'],
    ['Engine version', data.engine_version || '—'],
    ['Bars processed', String(m.bars_processed ?? '—')],
    ['Throughput', m.bars_per_second ? `${Number(m.bars_per_second).toLocaleString('en-IN')} bars/s` : '—'],
    ['Simulation time', m.simulation_duration != null ? `${(m.simulation_duration * 1000).toFixed(0)} ms` : '—'],
    ['Indicator warm-up', m.warmup_bars != null ? `${m.warmup_bars} bars` : '—'],
    ['Started', data.started_at ? new Date(data.started_at + 'Z').toLocaleString('en-IN') : '—'],
    ['Completed', data.completed_at ? new Date(data.completed_at + 'Z').toLocaleString('en-IN') : '—'],
    ['Cost profile', data.cost_profile_version_id || 'DEFAULT_EQUITY_INTRADAY_V1'],
  ];
  return (
    <div className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
      {rows.map(([k, v]) => (
        <div key={k} className="flex items-center justify-between gap-4 border-b border-white/[0.04] py-2 text-sm">
          <span className="text-slate-400">{k}</span>
          <span className="truncate font-mono text-xs text-slate-200" title={v}>
            {v}
          </span>
        </div>
      ))}
    </div>
  );
}

function TradeInspector({ trade, onClose }: { trade: TradeDTO | null; onClose: () => void }) {
  const t = trade;
  return (
    <Modal open={!!t} onClose={onClose} side title={t ? `Trade ${t.trade_identifier}` : ''} subtitle="Execution breakdown & indicator state at signal time">
      {t && (
        <div className="space-y-6">
          <div className={cn('rounded-2xl border p-5', t.net_pnl >= 0 ? 'border-teal-400/25 bg-teal-500/[0.07]' : 'border-rose-400/25 bg-rose-500/[0.07]')}>
            <div className="label">Net realised P&L</div>
            <div className={cn('mt-1 text-3xl font-bold', t.net_pnl >= 0 ? 'text-teal-300' : 'text-rose-300')}>
              <AnimatedNumber value={t.net_pnl} format={(v) => inr(v, { sign: true })} duration={0.7} />
            </div>
            <div className="mt-1 text-xs text-slate-400">
              {t.quantity} × {t.symbol} · closed by {humanize(t.exit_reason).toLowerCase()}
            </div>
          </div>

          <div className="relative grid grid-cols-2 gap-3">
            <Leg title="Entry ▲" price={t.entry_price} time={t.entry_time} tone="text-teal-300" />
            <Leg title="Exit ▼" price={t.exit_price} time={t.exit_time} tone="text-rose-300" />
          </div>

          <div className="space-y-2 rounded-2xl border border-white/[0.07] bg-ink-950/60 p-4 text-sm">
            <Row k="Gross P&L" v={inr(t.gross_pnl, { sign: true })} />
            <Row k="Statutory costs & brokerage" v={`−${inr(t.total_costs).replace('−', '')}`} tone="text-amber-200" />
            <div className="border-t border-white/[0.06] pt-2">
              <Row k="Net P&L" v={inr(t.net_pnl, { sign: true })} tone={t.net_pnl >= 0 ? 'text-teal-300' : 'text-rose-300'} bold />
            </div>
            {t.exit_price != null && (
              <Row k="Price move" v={pct(((t.exit_price - t.entry_price) / t.entry_price) * 100, { sign: true })} />
            )}
          </div>

          <IndicatorGrid title="Indicators at entry fill" values={t.entry_indicators} />
          <IndicatorGrid title="Indicators at exit fill" values={t.exit_indicators} />
        </div>
      )}
    </Modal>
  );
}

function Leg({ title, price, time, tone }: { title: string; price?: number; time?: string; tone: string }) {
  return (
    <div className="rounded-2xl border border-white/[0.07] bg-white/[0.02] p-4">
      <div className={cn('text-xs font-semibold', tone)}>{title}</div>
      <div className="tabular mt-1 text-lg font-bold text-white">{price != null ? `₹${num(price)}` : '—'}</div>
      <div className="text-xs text-slate-500">{time || 'open'}</div>
    </div>
  );
}

function Row({ k, v, tone, bold }: { k: string; v: string; tone?: string; bold?: boolean }) {
  return (
    <div className="flex justify-between">
      <span className="text-slate-400">{k}</span>
      <span className={cn('tabular', tone || 'text-white', bold && 'font-bold')}>{v}</span>
    </div>
  );
}

function IndicatorGrid({ title, values }: { title: string; values?: Record<string, number> }) {
  if (!values || !Object.keys(values).length) return null;
  return (
    <div>
      <div className="label mb-2 flex items-center gap-1.5">
        <Gauge className="h-3.5 w-3.5" /> {title}
      </div>
      <div className="grid grid-cols-2 gap-2">
        {Object.entries(values).map(([k, v]) => (
          <div key={k} className="flex items-center justify-between rounded-lg border border-white/[0.06] bg-white/[0.02] px-3 py-2 text-xs">
            <span className="text-slate-400">{indicatorLabel(k)}</span>
            <span className="tabular font-semibold text-sky-300">{num(v)}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
