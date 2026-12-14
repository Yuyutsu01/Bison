'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { AnimatePresence, motion } from 'framer-motion';
import { Cpu, GitBranch, Layers, LogIn, LogOut, Plus, Trash2 } from 'lucide-react';
import { api, apiError, StrategySummary } from '../../lib/api';
import { RequireAuth } from '../../lib/auth';
import { relativeTime } from '../../lib/format';
import { Button, Card, EmptyState, Modal, PageTransition, Pill, Skeleton, useToast } from '../../components/ui';
import RunBacktestModal, { RunButton } from '../../components/RunBacktestModal';

function StrategiesLibrary() {
  const toast = useToast();
  const [strategies, setStrategies] = useState<StrategySummary[] | null>(null);
  const [runFor, setRunFor] = useState<StrategySummary | null>(null);
  const [deleteFor, setDeleteFor] = useState<StrategySummary | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    api.strategies().then(setStrategies).catch(() => setStrategies([]));
  }, []);

  const confirmDelete = async () => {
    if (!deleteFor) return;
    setDeleting(true);
    try {
      await api.deleteStrategy(deleteFor.id);
      setStrategies((s) => s?.filter((x) => x.id !== deleteFor.id) ?? null);
      toast('success', 'Strategy deleted', deleteFor.name);
      setDeleteFor(null);
    } catch (err) {
      toast('error', 'Delete failed', apiError(err));
    } finally {
      setDeleting(false);
    }
  };

  return (
    <PageTransition>
      <div className="space-y-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="text-3xl font-bold tracking-tight text-white">Strategy library</h1>
            <p className="mt-1 text-sm text-slate-400">Versioned rule sets. Every save creates an immutable version.</p>
          </div>
          <Link href="/builder">
            <Button icon={<Plus className="h-4 w-4" />}>New strategy</Button>
          </Link>
        </div>

        {!strategies ? (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-44" />
            ))}
          </div>
        ) : strategies.length === 0 ? (
          <Card>
            <EmptyState
              icon={<Layers className="h-7 w-7" />}
              title="Your library is empty"
              body="Start from a template such as EMA crossover, RSI mean reversion or a Bollinger breakout, then tweak it."
              action={
                <Link href="/builder">
                  <Button icon={<Cpu className="h-4 w-4" />}>Build first strategy</Button>
                </Link>
              }
            />
          </Card>
        ) : (
          <motion.div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" initial="hidden" animate="show" variants={{ hidden: {}, show: { transition: { staggerChildren: 0.05 } } }}>
            <AnimatePresence>
              {strategies.map((s) => (
                <motion.div key={s.id} layout variants={{ hidden: { opacity: 0, y: 14 }, show: { opacity: 1, y: 0 } }} exit={{ opacity: 0, scale: 0.95 }}>
                  <Card hover className="flex h-full flex-col p-5">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <h3 className="truncate text-base font-semibold text-white">{s.name}</h3>
                        <p className="mt-1 line-clamp-2 min-h-[2.5rem] text-xs text-slate-400">{s.description || 'No description'}</p>
                      </div>
                      <span className="flex shrink-0 items-center gap-1 rounded-full border border-brand-400/25 bg-brand-500/10 px-2 py-0.5 font-mono text-[11px] font-semibold text-brand-200">
                        <GitBranch className="h-3 w-3" />v{s.current_version}
                      </span>
                    </div>
                    <div className="mt-4 flex flex-wrap items-center gap-1.5">
                      {s.symbol && <Pill>{s.symbol}</Pill>}
                      {s.timeframe && <Pill>{s.timeframe}</Pill>}
                      <Pill className="text-teal-300">
                        <LogIn className="h-3 w-3" /> {s.entry_rule_count ?? 0}
                      </Pill>
                      <Pill className="text-rose-300">
                        <LogOut className="h-3 w-3" /> {s.exit_rule_count ?? 0}
                      </Pill>
                    </div>
                    <div className="mt-auto flex items-center justify-between border-t border-white/[0.06] pt-4">
                      <span className="text-[11px] text-slate-500">Created {relativeTime(s.created_at)}</span>
                      <div className="flex items-center gap-1.5">
                        <button onClick={() => setDeleteFor(s)} aria-label="Delete strategy" className="rounded-lg p-2 text-slate-500 transition hover:bg-rose-500/10 hover:text-rose-300">
                          <Trash2 className="h-4 w-4" />
                        </button>
                        <Link href={`/builder?id=${s.id}`}>
                          <Button size="sm" variant="secondary" icon={<Cpu className="h-3.5 w-3.5" />}>
                            Edit
                          </Button>
                        </Link>
                        <RunButton onClick={() => setRunFor(s)} />
                      </div>
                    </div>
                  </Card>
                </motion.div>
              ))}
            </AnimatePresence>
          </motion.div>
        )}
      </div>

      <RunBacktestModal open={!!runFor} onClose={() => setRunFor(null)} strategyId={runFor?.id ?? null} strategyName={runFor?.name} version={runFor?.current_version} />
      <Modal open={!!deleteFor} onClose={() => setDeleteFor(null)} title={`Delete “${deleteFor?.name}”?`} subtitle="All versions and every backtest run on them will be permanently removed.">
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setDeleteFor(null)}>
            Cancel
          </Button>
          <Button variant="danger" loading={deleting} onClick={confirmDelete} icon={<Trash2 className="h-4 w-4" />}>
            Delete strategy
          </Button>
        </div>
      </Modal>
    </PageTransition>
  );
}

export default function Page() {
  return (
    <RequireAuth>
      <StrategiesLibrary />
    </RequireAuth>
  );
}
