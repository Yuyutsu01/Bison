'use client';

import React, { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { AnimatePresence, motion } from 'framer-motion';
import { Activity, ArrowUpRight, Cpu, Search } from 'lucide-react';
import { api, BacktestSummaryDTO, isActiveStatus } from '../../lib/api';
import { RequireAuth } from '../../lib/auth';
import { cn, inr, num, pct, relativeTime } from '../../lib/format';
import { Button, Card, EmptyState, PageTransition, Pill, Skeleton, StatusBadge, Tabs } from '../../components/ui';

type Filter = 'ALL' | 'COMPLETED' | 'ACTIVE' | 'FAILED';

function BacktestsList() {
  const [runs, setRuns] = useState<BacktestSummaryDTO[] | null>(null);
  const [filter, setFilter] = useState<Filter>('ALL');
  const [q, setQ] = useState('');

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const data = await api.backtests({ limit: 200 });
        setRuns(data);
        if (data.some((r) => isActiveStatus(r.status))) timer = setTimeout(load, 1500);
      } catch {
        setRuns([]);
      }
    };
    load();
    return () => clearTimeout(timer);
  }, []);

  const filtered = useMemo(() => {
    if (!runs) return [];
    return runs.filter((r) => {
      if (filter === 'COMPLETED' && r.status !== 'COMPLETED') return false;
      if (filter === 'ACTIVE' && !isActiveStatus(r.status)) return false;
      if (filter === 'FAILED' && !['FAILED', 'CANCELLED'].includes(r.status)) return false;
      if (q && !`${r.strategy_name} ${r.symbol}`.toLowerCase().includes(q.toLowerCase())) return false;
      return true;
    });
  }, [runs, filter, q]);

  const counts = useMemo(
    () => ({
      ALL: runs?.length ?? 0,
      COMPLETED: runs?.filter((r) => r.status === 'COMPLETED').length ?? 0,
      ACTIVE: runs?.filter((r) => isActiveStatus(r.status)).length ?? 0,
      FAILED: runs?.filter((r) => ['FAILED', 'CANCELLED'].includes(r.status)).length ?? 0,
    }),
    [runs]
  );

  return (
    <PageTransition>
      <div className="space-y-6">
        <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
          <div>
            <h1 className="text-3xl font-bold tracking-tight text-white">Backtests</h1>
            <p className="mt-1 text-sm text-slate-400">Every simulation you have run, reproducible by its run identity.</p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
              <input className="input w-56 pl-9" placeholder="Search strategy or symbol" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <Tabs
              layoutId="bt-filter"
              value={filter}
              onChange={setFilter}
              tabs={[
                { id: 'ALL', label: 'All', count: counts.ALL },
                { id: 'COMPLETED', label: 'Completed', count: counts.COMPLETED },
                { id: 'ACTIVE', label: 'Running', count: counts.ACTIVE },
                { id: 'FAILED', label: 'Failed', count: counts.FAILED },
              ]}
            />
          </div>
        </div>

        {!runs ? (
          <div className="space-y-3">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-20" />
            ))}
          </div>
        ) : runs.length === 0 ? (
          <Card>
            <EmptyState
              icon={<Activity className="h-7 w-7" />}
              title="No backtests yet"
              body="Design a strategy in the visual builder and launch your first simulation."
              action={
                <Link href="/builder">
                  <Button icon={<Cpu className="h-4 w-4" />}>Open builder</Button>
                </Link>
              }
            />
          </Card>
        ) : (
          <div className="space-y-3">
            <div className="hidden grid-cols-[1.6fr_0.8fr_1fr_0.7fr_0.7fr_0.7fr_0.6fr_24px] gap-4 px-5 text-[11px] font-semibold uppercase tracking-wider text-slate-500 lg:grid">
              <span>Strategy</span>
              <span>Status</span>
              <span className="text-right">Net P&L</span>
              <span className="text-right">Win rate</span>
              <span className="text-right">Sharpe</span>
              <span className="text-right">Max DD</span>
              <span className="text-right">Trades</span>
              <span />
            </div>
            <AnimatePresence initial={false}>
              {filtered.map((r, i) => (
                <motion.div key={r.id} layout initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ delay: Math.min(i * 0.03, 0.3) }}>
                  <Link href={`/backtests/${r.id}`}>
                    <Card hover className="grid grid-cols-2 items-center gap-4 px-5 py-4 lg:grid-cols-[1.6fr_0.8fr_1fr_0.7fr_0.7fr_0.7fr_0.6fr_24px]">
                      <div className="col-span-2 min-w-0 lg:col-span-1">
                        <div className="truncate font-semibold text-white">{r.strategy_name}</div>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                          {r.symbol && <Pill>{r.symbol}</Pill>}
                          {r.timeframe && <Pill>{r.timeframe}</Pill>}
                          <span>{relativeTime(r.created_at)}</span>
                        </div>
                      </div>
                      <div>
                        <StatusBadge status={r.status} />
                        {isActiveStatus(r.status) && (
                          <div className="mt-2 h-1 w-24 overflow-hidden rounded-full bg-white/10">
                            <motion.div className="h-full bg-gradient-to-r from-brand-500 to-teal-400" animate={{ width: `${r.progress}%` }} />
                          </div>
                        )}
                      </div>
                      <div className={cn('tabular text-right font-semibold', (r.total_net_pnl ?? 0) >= 0 ? 'text-teal-300' : 'text-rose-300')}>
                        {r.total_net_pnl != null ? inr(r.total_net_pnl, { sign: true }) : '—'}
                        {r.final_capital != null && (
                          <div className="text-[11px] font-normal text-slate-500">{pct(((r.final_capital - r.initial_capital) / r.initial_capital) * 100, { sign: true })}</div>
                        )}
                      </div>
                      <div className="tabular text-right text-slate-200">{r.win_rate != null ? `${num(r.win_rate, 1)}%` : '—'}</div>
                      <div className="tabular text-right text-slate-200">{r.sharpe_ratio != null ? num(r.sharpe_ratio) : '—'}</div>
                      <div className="tabular text-right text-rose-300/90">{r.max_drawdown_percent != null ? `−${num(r.max_drawdown_percent)}%` : '—'}</div>
                      <div className="tabular text-right text-slate-300">{r.total_trades}</div>
                      <ArrowUpRight className="hidden h-4 w-4 text-slate-500 lg:block" />
                    </Card>
                  </Link>
                </motion.div>
              ))}
            </AnimatePresence>
            {filtered.length === 0 && <div className="py-10 text-center text-sm text-slate-500">No backtests match this filter.</div>}
          </div>
        )}
      </div>
    </PageTransition>
  );
}

export default function Page() {
  return (
    <RequireAuth>
      <BacktestsList />
    </RequireAuth>
  );
}
