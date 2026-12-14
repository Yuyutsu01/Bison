'use client';

import React, { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { motion } from 'framer-motion';
import {
  Activity, ArrowRight, ArrowUpRight, Award, Cpu, Gauge, Layers, LineChart, Play, Receipt, ShieldCheck, Sparkles, Timer, TrendingUp, Zap,
} from 'lucide-react';
import { api, apiError, BacktestSummaryDTO, StrategySummary } from '../lib/api';
import { useAuth } from '../lib/auth';
import { TEMPLATES } from '../lib/strategy';
import { cn, inr, num, relativeTime } from '../lib/format';
import { AnimatedNumber, Button, Card, PageTransition, Pill, Reveal, SectionTitle, Skeleton, StatusBadge, useToast } from '../components/ui';
import Ticker from '../components/Ticker';

export default function HomePage() {
  const { token, ready } = useAuth();
  if (!ready) return null;
  return token ? <Dashboard /> : <Landing />;
}

// ---------------------------------------------------------------- Landing

const HERO_PATH = 'M0,150 C40,140 60,160 90,130 C120,100 140,118 170,96 C200,74 215,92 245,70 C275,48 290,66 320,52 C350,38 370,58 400,34 C430,12 450,30 480,18';

function HeroVisual() {
  return (
    <div className="relative">
      <div className="absolute -inset-6 rounded-[2rem] bg-gradient-to-tr from-brand-600/30 via-transparent to-teal-500/20 blur-2xl" />
      <div className="gradient-border glass relative rounded-3xl p-6">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full bg-rose-400/80" />
            <span className="h-2.5 w-2.5 rounded-full bg-amber-400/80" />
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-400/80" />
          </div>
          <span className="font-mono text-[11px] text-slate-500">NIFTY · 5m · EMA 20/50</span>
        </div>
        <svg viewBox="0 0 480 180" className="h-48 w-full overflow-visible">
          <defs>
            <linearGradient id="heroStroke" x1="0" x2="1">
              <stop offset="0%" stopColor="#818cf8" />
              <stop offset="100%" stopColor="#2dd4bf" />
            </linearGradient>
            <linearGradient id="heroFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#6366f1" stopOpacity="0.35" />
              <stop offset="100%" stopColor="#6366f1" stopOpacity="0" />
            </linearGradient>
          </defs>
          {[40, 80, 120, 160].map((y) => (
            <line key={y} x1="0" x2="480" y1={y} y2={y} stroke="rgba(255,255,255,0.05)" />
          ))}
          <motion.path d={`${HERO_PATH} L480,180 L0,180 Z`} fill="url(#heroFill)" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.2, duration: 1 }} />
          <motion.path d={HERO_PATH} fill="none" stroke="url(#heroStroke)" strokeWidth="3" strokeLinecap="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 2, ease: 'easeInOut' }} />
          {[
            { x: 90, y: 130, up: true, d: 0.7 },
            { x: 245, y: 70, up: false, d: 1.2 },
            { x: 320, y: 52, up: true, d: 1.5 },
            { x: 480, y: 18, up: false, d: 1.9 },
          ].map((m, i) => (
            <motion.g key={i} initial={{ opacity: 0, scale: 0 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: m.d, type: 'spring' }} style={{ transformOrigin: `${m.x}px ${m.y}px` }}>
              <circle cx={m.x} cy={m.y} r="11" fill={m.up ? 'rgba(0,168,136,0.2)' : 'rgba(235,98,99,0.2)'} />
              <path d={m.up ? `M${m.x},${m.y - 5} L${m.x + 5},${m.y + 4} L${m.x - 5},${m.y + 4} Z` : `M${m.x},${m.y + 5} L${m.x + 5},${m.y - 4} L${m.x - 5},${m.y - 4} Z`} fill={m.up ? '#00a888' : '#eb6263'} />
            </motion.g>
          ))}
        </svg>
        <div className="mt-4 grid grid-cols-3 gap-3">
          {[
            { k: 'Net P&L', v: '+₹48,210', c: 'text-teal-300' },
            { k: 'Sharpe', v: '1.84', c: 'text-white' },
            { k: 'Max DD', v: '−2.1%', c: 'text-rose-300' },
          ].map((s, i) => (
            <motion.div key={s.k} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 2 + i * 0.12 }} className="rounded-xl border border-white/[0.06] bg-white/[0.03] p-3">
              <div className="text-[10px] uppercase tracking-widest text-slate-500">{s.k}</div>
              <div className={cn('tabular mt-1 font-bold', s.c)}>{s.v}</div>
            </motion.div>
          ))}
        </div>
        <p className="mt-3 text-center text-[10px] text-slate-600">Illustrative preview</p>
      </div>
      <motion.div initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 2.4 }} className="glass absolute -right-4 -top-5 hidden animate-float items-center gap-2 px-3 py-2 text-xs sm:flex">
        <ShieldCheck className="h-4 w-4 text-teal-300" /> Zero look-ahead
      </motion.div>
      <motion.div initial={{ opacity: 0, x: -20 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 2.6 }} className="glass absolute -bottom-5 -left-4 hidden animate-float items-center gap-2 px-3 py-2 text-xs [animation-delay:-3s] sm:flex">
        <Receipt className="h-4 w-4 text-amber-300" /> STT · GST · Stamp duty
      </motion.div>
    </div>
  );
}

const FEATURES = [
  { icon: ShieldCheck, title: 'Zero look-ahead bias', body: 'Signals on bar t close fill strictly at bar t+1 open. Future data never leaks into decisions.', tint: 'text-teal-300' },
  { icon: Receipt, title: 'Real Indian friction', body: 'Brokerage caps, STT, exchange turnover, SEBI fees, stamp duty and 18% GST, applied per fill from versioned profiles.', tint: 'text-amber-300' },
  { icon: Cpu, title: 'No-code rule builder', body: 'EMA, SMA, RSI, MACD, Bollinger and ATR with crossovers, AND/OR groups and separate exit logic.', tint: 'text-brand-300' },
  { icon: Gauge, title: 'Risk engine built in', body: 'Stop loss, target, trailing stop, max holding period and intraday square-off with conservative intrabar handling.', tint: 'text-rose-300' },
  { icon: Timer, title: 'Live, cancellable runs', body: 'Background execution with streaming progress and cooperative cancellation. Results persist atomically.', tint: 'text-sky-300' },
  { icon: LineChart, title: 'Trade inspector', body: 'Equity, drawdown, fills on price, cost breakdown and indicator snapshots for every single trade.', tint: 'text-fuchsia-300' },
];

function Landing() {
  return (
    <PageTransition>
      <section className="grid items-center gap-14 pb-14 pt-10 lg:grid-cols-[1.1fr_1fr] lg:pt-16">
        <div className="space-y-7">
          <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="inline-flex items-center gap-2 rounded-full border border-brand-400/25 bg-brand-500/10 px-3 py-1 text-xs font-semibold text-brand-200">
            <Sparkles className="h-3.5 w-3.5" /> Built for NIFTY, BANKNIFTY & NSE equities
          </motion.div>
          <motion.h1 initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.08 }} className="text-5xl font-bold leading-[1.02] tracking-tight sm:text-6xl">
            <span className="text-gradient">Test your edge</span>
            <br />
            <span className="text-white">before the market does.</span>
          </motion.h1>
          <motion.p initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.16 }} className="max-w-xl text-lg leading-relaxed text-slate-400">
            Bison is an event-driven backtesting platform for Indian traders. Design rules visually, simulate with realistic fills and statutory costs, and see exactly why every trade made or lost money.
          </motion.p>
          <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.24 }} className="flex flex-wrap items-center gap-3">
            <Link href="/register">
              <Button size="lg" icon={<Zap className="h-5 w-5" />}>
                Start backtesting free
              </Button>
            </Link>
            <Link href="/login">
              <Button size="lg" variant="secondary">
                Sign in <ArrowRight className="h-4 w-4" />
              </Button>
            </Link>
          </motion.div>
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.4 }} className="flex flex-wrap gap-6 pt-2 text-sm text-slate-400">
            {['6 indicators', '8 instruments', '3 cost profiles', '4 timeframes'].map((s) => (
              <span key={s} className="flex items-center gap-2">
                <span className="h-1.5 w-1.5 rounded-full bg-teal-400" /> {s}
              </span>
            ))}
          </motion.div>
        </div>
        <HeroVisual />
      </section>

      <Ticker />

      <section className="py-20">
        <Reveal className="mx-auto mb-12 max-w-2xl text-center">
          <h2 className="text-3xl font-bold tracking-tight text-white sm:text-4xl">An honest backtest, end to end</h2>
          <p className="mt-3 text-slate-400">Most retail backtesters flatter you. Bison is engineered to tell the truth.</p>
        </Reveal>
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((f, i) => {
            const Icon = f.icon;
            return (
              <Reveal key={f.title} delay={i * 0.06}>
                <Card hover className="h-full p-6">
                  <div className={cn('mb-4 grid h-11 w-11 place-items-center rounded-xl border border-white/10 bg-white/[0.04] transition-transform duration-300 group-hover:scale-110 group-hover:rotate-3', f.tint)}>
                    <Icon className="h-5 w-5" />
                  </div>
                  <h3 className="font-semibold text-white">{f.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-slate-400">{f.body}</p>
                </Card>
              </Reveal>
            );
          })}
        </div>
      </section>

      <section className="pb-10">
        <Reveal>
          <Card className="gradient-border overflow-hidden p-10 text-center" spotlight={false}>
            <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top,rgba(99,102,241,0.25),transparent_60%)]" />
            <h2 className="relative text-3xl font-bold text-white">Your first backtest is 60 seconds away.</h2>
            <p className="relative mt-2 text-slate-400">Pick a template, choose NIFTY, hit run.</p>
            <Link href="/register" className="relative mt-6 inline-block">
              <Button size="lg" icon={<Play className="h-4 w-4 fill-current" />}>
                Create free account
              </Button>
            </Link>
          </Card>
        </Reveal>
      </section>
    </PageTransition>
  );
}

// ---------------------------------------------------------------- Dashboard

function Dashboard() {
  const router = useRouter();
  const toast = useToast();
  const { user } = useAuth();
  const [runs, setRuns] = useState<BacktestSummaryDTO[] | null>(null);
  const [strategies, setStrategies] = useState<StrategySummary[] | null>(null);
  const [launching, setLaunching] = useState(false);

  useEffect(() => {
    api.backtests({ limit: 50 }).then(setRuns).catch(() => setRuns([]));
    api.strategies().then(setStrategies).catch(() => setStrategies([]));
  }, []);

  const completed = useMemo(() => (runs || []).filter((r) => r.status === 'COMPLETED'), [runs]);
  const best = completed.reduce<BacktestSummaryDTO | null>((b, r) => (!b || (r.total_net_pnl ?? 0) > (b.total_net_pnl ?? 0) ? r : b), null);
  const avgSharpe = completed.length ? completed.reduce((a, r) => a + (r.sharpe_ratio ?? 0), 0) / completed.length : 0;
  const totalTrades = completed.reduce((a, r) => a + r.total_trades, 0);

  const launchDemo = async () => {
    setLaunching(true);
    try {
      const strat = await api.createStrategy(TEMPLATES[0].build());
      const run = await api.runBacktest({
        strategy_id: strat.id,
        initial_capital: 1500000,
        slippage_type: 'PERCENTAGE',
        slippage_value: 0.0005,
        cost_profile_version_id: 'DEFAULT_EQUITY_INTRADAY_V1',
      });
      router.push(`/backtests/${run.id}`);
    } catch (err) {
      toast('error', 'Could not launch demo', apiError(err));
      setLaunching(false);
    }
  };

  const hour = new Date().getHours();
  const greet = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  const firstName = (user?.full_name || '').split(' ')[0];

  const kpis = [
    { label: 'Strategies', value: strategies?.length ?? 0, fmt: (v: number) => Math.round(v).toString(), icon: Layers, tint: 'from-brand-500/25' },
    { label: 'Completed runs', value: completed.length, fmt: (v: number) => Math.round(v).toString(), icon: Activity, tint: 'from-sky-500/25' },
    { label: 'Trades simulated', value: totalTrades, fmt: (v: number) => Math.round(v).toLocaleString('en-IN'), icon: TrendingUp, tint: 'from-teal-500/25' },
    { label: 'Average Sharpe', value: avgSharpe, fmt: (v: number) => v.toFixed(2), icon: Award, tint: 'from-amber-500/25' },
  ];

  return (
    <PageTransition>
      <div className="space-y-8">
        <div className="flex flex-col gap-5 pt-2 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <p className="text-sm text-slate-400">{greet}{firstName ? `, ${firstName}` : ''} 👋</p>
            <h1 className="mt-1 text-3xl font-bold tracking-tight text-white sm:text-4xl">
              Your <span className="text-gradient">quant workspace</span>
            </h1>
          </div>
          <div className="flex flex-wrap gap-3">
            <Button variant="secondary" onClick={launchDemo} loading={launching} icon={<Zap className="h-4 w-4 text-amber-300" />}>
              1-click NIFTY demo
            </Button>
            <Link href="/builder">
              <Button icon={<Cpu className="h-4 w-4" />}>New strategy</Button>
            </Link>
          </div>
        </div>

        <Ticker />

        <motion.div className="grid grid-cols-2 gap-4 lg:grid-cols-4" initial="hidden" animate="show" variants={{ hidden: {}, show: { transition: { staggerChildren: 0.07 } } }}>
          {kpis.map((k) => {
            const Icon = k.icon;
            return (
              <motion.div key={k.label} variants={{ hidden: { opacity: 0, y: 14 }, show: { opacity: 1, y: 0 } }}>
                <Card hover className="p-5">
                  <div className={cn('pointer-events-none absolute -right-8 -top-8 h-24 w-24 rounded-full bg-gradient-to-br to-transparent blur-2xl', k.tint)} />
                  <div className="flex items-center justify-between">
                    <span className="label">{k.label}</span>
                    <Icon className="h-4 w-4 text-slate-500" />
                  </div>
                  <div className="mt-3 text-3xl font-bold text-white">{runs && strategies ? <AnimatedNumber value={k.value} format={k.fmt} /> : <Skeleton className="h-9 w-16" />}</div>
                </Card>
              </motion.div>
            );
          })}
        </motion.div>

        <div className="grid gap-6 lg:grid-cols-3">
          <Card className="p-6 lg:col-span-2">
            <SectionTitle
              icon={<Activity className="h-4 w-4" />}
              title="Recent backtests"
              subtitle="Latest simulations across all strategies"
              action={
                <Link href="/backtests" className="flex items-center gap-1 text-xs font-semibold text-brand-300 hover:text-brand-200">
                  View all <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              }
            />
            {!runs ? (
              <div className="space-y-2">
                {Array.from({ length: 4 }).map((_, i) => (
                  <Skeleton key={i} className="h-14" />
                ))}
              </div>
            ) : runs.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-white/10 p-10 text-center">
                <p className="text-sm text-slate-400">No runs yet. Try the 1-click demo to see a full report.</p>
                <Button className="mt-4" onClick={launchDemo} loading={launching} icon={<Play className="h-4 w-4 fill-current" />}>
                  Run demo backtest
                </Button>
              </div>
            ) : (
              <div className="space-y-1">
                {runs.slice(0, 7).map((r, i) => {
                  const maxAbs = Math.max(1, ...runs.slice(0, 7).map((x) => Math.abs(x.total_net_pnl ?? 0)));
                  const w = Math.abs(r.total_net_pnl ?? 0) / maxAbs;
                  const pos = (r.total_net_pnl ?? 0) >= 0;
                  return (
                    <motion.div key={r.id} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.05 }}>
                      <Link href={`/backtests/${r.id}`} className="group grid grid-cols-[1fr_auto] items-center gap-4 rounded-xl px-3 py-3 transition hover:bg-white/[0.04] sm:grid-cols-[1.4fr_120px_1fr_20px]">
                        <div className="min-w-0">
                          <div className="truncate text-sm font-medium text-white">{r.strategy_name}</div>
                          <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-slate-500">
                            {r.symbol && <Pill>{r.symbol}</Pill>} {relativeTime(r.created_at)}
                          </div>
                        </div>
                        <div className="hidden sm:block">
                          <StatusBadge status={r.status} />
                        </div>
                        <div className="flex items-center justify-end gap-3">
                          {r.status === 'COMPLETED' && (
                            <div className="hidden h-1.5 w-24 overflow-hidden rounded-full bg-white/[0.05] md:block">
                              <motion.div className={cn('h-full rounded-full', pos ? 'bg-viz-gain' : 'bg-viz-loss')} initial={{ width: 0 }} animate={{ width: `${w * 100}%` }} transition={{ duration: 0.8, delay: 0.2 + i * 0.05 }} />
                            </div>
                          )}
                          <span className={cn('tabular w-28 text-right text-sm font-semibold', r.total_net_pnl == null ? 'text-slate-500' : pos ? 'text-teal-300' : 'text-rose-300')}>
                            {r.total_net_pnl != null ? inr(r.total_net_pnl, { sign: true }) : '—'}
                          </span>
                        </div>
                        <ArrowUpRight className="hidden h-4 w-4 text-slate-600 transition group-hover:text-white sm:block" />
                      </Link>
                    </motion.div>
                  );
                })}
              </div>
            )}
          </Card>

          <div className="space-y-6">
            {best && (
              <Card className="gradient-border p-6" spotlight={false}>
                <div className="label flex items-center gap-1.5">
                  <Award className="h-3.5 w-3.5 text-amber-300" /> Best run
                </div>
                <div className="mt-2 truncate text-base font-semibold text-white">{best.strategy_name}</div>
                <div className={cn('mt-1 text-3xl font-bold', (best.total_net_pnl ?? 0) >= 0 ? 'text-teal-300' : 'text-rose-300')}>
                  <AnimatedNumber value={best.total_net_pnl ?? 0} format={(v) => inr(v, { sign: true })} />
                </div>
                <div className="mt-3 grid grid-cols-3 gap-2 text-xs">
                  <div>
                    <div className="text-slate-500">Win</div>
                    <div className="tabular text-white">{num(best.win_rate ?? 0, 1)}%</div>
                  </div>
                  <div>
                    <div className="text-slate-500">Sharpe</div>
                    <div className="tabular text-white">{num(best.sharpe_ratio ?? 0)}</div>
                  </div>
                  <div>
                    <div className="text-slate-500">Trades</div>
                    <div className="tabular text-white">{best.total_trades}</div>
                  </div>
                </div>
                <Link href={`/backtests/${best.id}`} className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-brand-300">
                  Open report <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </Card>
            )}

            <Card className="p-6">
              <SectionTitle icon={<Layers className="h-4 w-4" />} title="Strategies" />
              {!strategies ? (
                <Skeleton className="h-32" />
              ) : strategies.length === 0 ? (
                <p className="text-sm text-slate-400">No strategies yet.</p>
              ) : (
                <div className="space-y-1">
                  {strategies.slice(0, 5).map((s) => (
                    <Link key={s.id} href={`/builder?id=${s.id}`} className="flex items-center justify-between rounded-xl px-3 py-2.5 transition hover:bg-white/[0.04]">
                      <div className="min-w-0">
                        <div className="truncate text-sm text-white">{s.name}</div>
                        <div className="text-[11px] text-slate-500">
                          {s.symbol} · {s.timeframe} · v{s.current_version}
                        </div>
                      </div>
                      <ArrowRight className="h-4 w-4 text-slate-600" />
                    </Link>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </div>
      </div>
    </PageTransition>
  );
}
