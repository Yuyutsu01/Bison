'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertTriangle, CheckCircle2, Cpu, GitBranch, LogIn, LogOut as ExitIcon, Plus, Rocket, Save, ShieldAlert, Sparkles, Trash2, Wand2, Scale,
} from 'lucide-react';
import { api, apiErrors, Condition, Instrument, Operand, RuleGroup, StrategyDSL } from '../lib/api';
import {
  INDICATORS, OPERATORS, PRICE_FIELDS, TEMPLATES, TIMEFRAMES, defaultIndicator, defaultOperand, describeCondition, normaliseDSL,
} from '../lib/strategy';
import { cn, inr } from '../lib/format';
import { Button, Card, Field, PageTransition, SectionTitle, Skeleton, Toggle, useToast } from './ui';
import RunBacktestModal from './RunBacktestModal';
import { builderSearchParams } from '../lib/instrumentSearch';

type Group = 'entry' | 'exit';

export default function VisualBuilder() {
  const router = useRouter();
  const params = useSearchParams();
  const editId = params.get('id');
  const toast = useToast();

  const [dsl, setDsl] = useState<StrategyDSL>(() => normaliseDSL(TEMPLATES[0].build()));
  const [loading, setLoading] = useState(!!editId);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [lastPrice, setLastPrice] = useState<number | null>(null);
  const [validation, setValidation] = useState<{ state: 'idle' | 'checking' | 'valid' | 'invalid'; errors: string[] }>({ state: 'idle', errors: [] });
  const [saving, setSaving] = useState(false);
  const [savedId, setSavedId] = useState<string | null>(editId);
  const [savedVersion, setSavedVersion] = useState<number | undefined>(undefined);
  const [currentVersion, setCurrentVersion] = useState<number | null>(null);
  const [runOpen, setRunOpen] = useState(false);
  const [dirty, setDirty] = useState(false);

  const [query, setQuery] = useState('');

  // Instrument search: debounced, EQ/INDEX only; empty box shows the default instruments.
  useEffect(() => {
    const q = query.trim();
    const handle = setTimeout(() => {
      api.instruments(builderSearchParams(q)).then(setInstruments).catch(() => {});
    }, q ? 250 : 0);
    return () => clearTimeout(handle);
  }, [query]);

  useEffect(() => {
    if (!editId) return;
    setLoading(true);
    api
      .strategy(editId)
      .then((s) => {
        setDsl(normaliseDSL(s.dsl));
        setCurrentVersion(s.current_version);
        setSavedVersion(s.current_version);
      })
      .catch((err) => toast('error', 'Could not load strategy', apiErrors(err)[0]))
      .finally(() => setLoading(false));
  }, [editId, toast]);

  useEffect(() => {
    setLastPrice(null);
    api
      .candles(dsl.instrument.symbol, '1d', 1)
      .then((c) => setLastPrice(c[c.length - 1]?.close ?? null))
      .catch(() => {});
  }, [dsl.instrument.symbol]);

  // Debounced live validation
  const validateTimer = useRef<ReturnType<typeof setTimeout>>();
  useEffect(() => {
    if (loading) return;
    clearTimeout(validateTimer.current);
    setValidation((v) => ({ ...v, state: 'checking' }));
    validateTimer.current = setTimeout(async () => {
      try {
        const res = await api.validateStrategy(dsl);
        setValidation({ state: res.is_valid ? 'valid' : 'invalid', errors: res.errors });
      } catch (err) {
        setValidation({ state: 'invalid', errors: apiErrors(err, 'Validation failed.') });
      }
    }, 450);
    return () => clearTimeout(validateTimer.current);
  }, [dsl, loading]);

  const update = (fn: (d: StrategyDSL) => StrategyDSL) => {
    setDsl((d) => fn(structuredClone(d)));
    setDirty(true);
  };

  const setGroup = (g: Group, fn: (rg: RuleGroup) => RuleGroup) => update((d) => ({ ...d, [g]: fn(d[g]) }));

  const applyTemplate = (id: string) => {
    const t = TEMPLATES.find((x) => x.id === id);
    if (!t) return;
    const built = normaliseDSL(t.build());
    update((d) => ({ ...built, instrument: d.instrument, name: editId ? d.name : built.name }));
    toast('info', `Template applied: ${t.name}`);
  };

  const save = async (): Promise<{ id: string; version: number } | null> => {
    setSaving(true);
    try {
      let out: { id: string; version: number };
      if (savedId) {
        const res = await api.newVersion(savedId, dsl);
        out = { id: res.id, version: res.current_version };
        toast('success', `Saved as version v${res.current_version}`, 'Previous versions stay intact for reproducible backtests.');
      } else {
        const res = await api.createStrategy(dsl);
        out = { id: res.id, version: res.current_version };
        toast('success', 'Strategy created', dsl.name);
        router.replace(`/builder?id=${res.id}`);
      }
      setSavedId(out.id);
      setSavedVersion(out.version);
      setCurrentVersion(out.version);
      setDirty(false);
      return out;
    } catch (err) {
      const errs = apiErrors(err, 'Failed to save strategy.');
      setValidation({ state: 'invalid', errors: errs });
      toast('error', 'Save failed', errs[0]);
      return null;
    } finally {
      setSaving(false);
    }
  };

  const saveAndRun = async () => {
    if (!savedId || dirty) {
      const res = await save();
      if (!res) return;
    }
    setRunOpen(true);
  };

  const notional = lastPrice && dsl.position_sizing.type === 'FIXED_QUANTITY' ? lastPrice * dsl.position_sizing.value : null;

  if (loading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-28" />
        <div className="grid gap-6 lg:grid-cols-3">
          <Skeleton className="h-72" />
          <Skeleton className="h-72 lg:col-span-2" />
        </div>
        <Skeleton className="h-64" />
      </div>
    );
  }

  return (
    <PageTransition>
      <div className="space-y-6">
        {/* Header */}
        <Card className="gradient-border p-6" spotlight={false}>
          <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
            <div className="min-w-0 flex-1 space-y-2">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.16em] text-brand-300">
                <Cpu className="h-4 w-4" /> Visual strategy builder
                {currentVersion && <span className="rounded-md bg-white/10 px-1.5 py-0.5 font-mono normal-case tracking-normal text-slate-300">v{currentVersion}</span>}
                {dirty && <span className="rounded-md bg-amber-500/15 px-1.5 py-0.5 normal-case tracking-normal text-amber-300">unsaved</span>}
              </div>
              <input
                aria-label="Strategy name"
                value={dsl.name}
                onChange={(e) => update((d) => ({ ...d, name: e.target.value }))}
                className="w-full bg-transparent text-2xl font-bold text-white outline-none placeholder:text-slate-600 sm:text-3xl"
                placeholder="Name your strategy"
              />
              <input
                aria-label="Description"
                value={dsl.description || ''}
                onChange={(e) => update((d) => ({ ...d, description: e.target.value }))}
                className="w-full bg-transparent text-sm text-slate-400 outline-none placeholder:text-slate-600"
                placeholder="Add a short description…"
              />
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <ValidationChip state={validation.state} count={validation.errors.length} />
              <Button variant="secondary" onClick={save} loading={saving} icon={<Save className="h-4 w-4" />} disabled={validation.state === 'invalid'}>
                {savedId ? 'Save version' : 'Save'}
              </Button>
              <Button onClick={saveAndRun} disabled={validation.state === 'invalid' || saving} icon={<Rocket className="h-4 w-4" />}>
                Backtest
              </Button>
            </div>
          </div>

          <AnimatePresence>
            {validation.state === 'invalid' && validation.errors.length > 0 && (
              <motion.ul initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} className="mt-5 space-y-1 overflow-hidden rounded-xl border border-rose-400/20 bg-rose-500/[0.07] p-4 text-sm text-rose-200">
                {validation.errors.map((e, i) => (
                  <li key={i} className="flex gap-2">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-300" />
                    {e}
                  </li>
                ))}
              </motion.ul>
            )}
          </AnimatePresence>
        </Card>

        {/* Templates */}
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {TEMPLATES.map((t, i) => (
            <motion.button
              key={t.id}
              onClick={() => applyTemplate(t.id)}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: i * 0.05 }}
              whileHover={{ y: -3 }}
              className="glass group p-4 text-left transition hover:border-white/20"
            >
              <div className={cn('mb-3 h-1 w-10 rounded-full bg-gradient-to-r transition-all duration-300 group-hover:w-16', t.accent)} />
              <div className="flex items-center gap-1.5 text-sm font-semibold text-white">
                <Wand2 className="h-3.5 w-3.5 text-slate-400" /> {t.name}
              </div>
              <div className="mt-1 text-xs leading-relaxed text-slate-400">{t.tagline}</div>
            </motion.button>
          ))}
        </div>

        <div className="grid gap-6 lg:grid-cols-3">
          {/* Instrument */}
          <Card className="p-6">
            <SectionTitle icon={<Sparkles className="h-4 w-4" />} title="Market" subtitle="Instrument & bar interval" />
            <input
              type="search"
              className="input mb-2"
              placeholder="Search symbol or name…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              aria-label="Search instruments"
            />
            <div className="grid grid-cols-2 gap-2">
              {(instruments.length || query.trim() ? instruments : [{ symbol: 'NIFTY', name: 'NIFTY 50' } as Instrument]).map((inst) => {
                const active = inst.symbol === dsl.instrument.symbol;
                return (
                  <button
                    key={inst.symbol}
                    onClick={() => update((d) => ({ ...d, instrument: { ...d.instrument, symbol: inst.symbol, exchange: inst.exchange || 'NSE' } }))}
                    className={cn('relative rounded-xl border px-3 py-2.5 text-left transition', active ? 'border-brand-400/50 bg-brand-500/10' : 'border-white/[0.07] bg-white/[0.02] hover:border-white/20')}
                  >
                    {active && <motion.span layoutId="inst-active" className="absolute inset-0 rounded-xl ring-1 ring-brand-400/60" />}
                    <div className="text-xs font-bold text-white">{inst.symbol}</div>
                    <div className="truncate text-[10px] text-slate-500">{inst.name}</div>
                  </button>
                );
              })}
              {query.trim() && instruments.length === 0 && (
                <div className="col-span-2 py-2 text-center text-xs text-slate-500">No instruments match.</div>
              )}
            </div>
            <div className="mt-4">
              <span className="label">Timeframe</span>
              <div className="mt-1.5 grid grid-cols-4 gap-1 rounded-xl border border-white/10 bg-ink-950/60 p-1">
                {TIMEFRAMES.map((tf) => (
                  <button
                    key={tf.value}
                    onClick={() => update((d) => ({ ...d, instrument: { ...d.instrument, timeframe: tf.value } }))}
                    className={cn('relative rounded-lg py-1.5 text-xs font-semibold transition-colors', dsl.instrument.timeframe === tf.value ? 'text-white' : 'text-slate-400 hover:text-white')}
                  >
                    {dsl.instrument.timeframe === tf.value && <motion.span layoutId="tf-pill" className="absolute inset-0 rounded-lg bg-white/10" />}
                    <span className="relative">{tf.label}</span>
                  </button>
                ))}
              </div>
            </div>
          </Card>

          {/* Risk & sizing */}
          <Card className="p-6 lg:col-span-2">
            <SectionTitle icon={<ShieldAlert className="h-4 w-4" />} title="Risk & position sizing" subtitle="Leave a field empty to disable that control" />
            <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
              <OptionalNumber label="Stop loss %" value={dsl.risk.stop_loss_percent} step={0.1} onChange={(v) => update((d) => ({ ...d, risk: { ...d.risk, stop_loss_percent: v } }))} />
              <OptionalNumber label="Target %" value={dsl.risk.target_percent} step={0.1} onChange={(v) => update((d) => ({ ...d, risk: { ...d.risk, target_percent: v } }))} />
              <OptionalNumber label="Trailing stop %" value={dsl.risk.trailing_stop_percent} step={0.1} onChange={(v) => update((d) => ({ ...d, risk: { ...d.risk, trailing_stop_percent: v } }))} />
              <OptionalNumber label="Max bars held" value={dsl.risk.max_holding_bars} step={1} integer onChange={(v) => update((d) => ({ ...d, risk: { ...d.risk, max_holding_bars: v } }))} />
            </div>
            <div className="mt-5 grid gap-4 border-t border-white/[0.06] pt-5 md:grid-cols-3">
              <Field label="Sizing method">
                <select
                  className="input"
                  value={dsl.position_sizing.type}
                  onChange={(e) =>
                    update((d) => ({ ...d, position_sizing: { type: e.target.value, value: e.target.value === 'PERCENT_OF_CAPITAL' ? 25 : 50 } }))
                  }
                >
                  <option value="FIXED_QUANTITY">Fixed quantity</option>
                  <option value="PERCENT_OF_CAPITAL">% of available cash</option>
                </select>
              </Field>
              <Field
                label={dsl.position_sizing.type === 'FIXED_QUANTITY' ? 'Quantity (units)' : 'Allocation %'}
                hint={notional ? `≈ ${inr(notional, { compact: true })} notional at last close` : undefined}
              >
                <input type="number" min={0} className="input tabular" value={dsl.position_sizing.value} onChange={(e) => update((d) => ({ ...d, position_sizing: { ...d.position_sizing, value: Number(e.target.value) } }))} />
              </Field>
              <div className="flex items-end pb-2">
                <Toggle checked={dsl.risk.end_of_day_exit} onChange={(v) => update((d) => ({ ...d, risk: { ...d.risk, end_of_day_exit: v } }))} label="Square off intraday at session close" />
              </div>
            </div>
          </Card>
        </div>

        {/* Rule groups */}
        <div className="grid gap-6 xl:grid-cols-2">
          <RuleGroupEditor kind="entry" group={dsl.entry} onChange={(fn) => setGroup('entry', fn)} />
          <RuleGroupEditor kind="exit" group={dsl.exit} onChange={(fn) => setGroup('exit', fn)} />
        </div>
      </div>

      <RunBacktestModal open={runOpen} onClose={() => setRunOpen(false)} strategyId={savedId} strategyName={dsl.name} version={savedVersion} />
    </PageTransition>
  );
}

function ValidationChip({ state, count }: { state: string; count: number }) {
  const map: Record<string, { cls: string; text: string; icon: React.ReactNode }> = {
    idle: { cls: 'text-slate-400 border-white/10', text: 'Not validated', icon: null },
    checking: { cls: 'text-slate-300 border-white/10', text: 'Validating…', icon: <span className="h-2 w-2 animate-pulse rounded-full bg-slate-300" /> },
    valid: { cls: 'text-emerald-300 border-emerald-400/30 bg-emerald-500/10', text: 'Rules valid', icon: <CheckCircle2 className="h-3.5 w-3.5" /> },
    invalid: { cls: 'text-rose-300 border-rose-400/30 bg-rose-500/10', text: `${count} issue${count === 1 ? '' : 's'}`, icon: <AlertTriangle className="h-3.5 w-3.5" /> },
  };
  const m = map[state];
  return (
    <motion.span key={state} initial={{ scale: 0.9, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} className={cn('inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold', m.cls)}>
      {m.icon}
      {m.text}
    </motion.span>
  );
}

function OptionalNumber({ label, value, onChange, step, integer }: { label: string; value?: number | null; onChange: (v: number | null) => void; step: number; integer?: boolean }) {
  return (
    <Field label={label}>
      <input
        type="number"
        min={0}
        step={step}
        placeholder="off"
        className="input tabular"
        value={value ?? ''}
        onChange={(e) => {
          const raw = e.target.value;
          if (raw === '') return onChange(null);
          const n = integer ? parseInt(raw, 10) : parseFloat(raw);
          onChange(Number.isNaN(n) ? null : n);
        }}
      />
    </Field>
  );
}

function RuleGroupEditor({ kind, group, onChange }: { kind: Group; group: RuleGroup; onChange: (fn: (rg: RuleGroup) => RuleGroup) => void }) {
  const isEntry = kind === 'entry';
  const add = () =>
    onChange((g) => ({
      ...g,
      conditions: [...g.conditions, { left: defaultIndicator('RSI'), operator: isEntry ? 'GREATER_THAN' : 'LESS_THAN', right: { type: 'constant', value: 50 } }],
    }));
  const setCond = (idx: number, c: Condition) => onChange((g) => ({ ...g, conditions: g.conditions.map((x, i) => (i === idx ? c : x)) }));
  const remove = (idx: number) => onChange((g) => ({ ...g, conditions: g.conditions.filter((_, i) => i !== idx) }));

  return (
    <Card className="p-6">
      <SectionTitle
        icon={isEntry ? <LogIn className="h-4 w-4" /> : <ExitIcon className="h-4 w-4" />}
        title={isEntry ? 'Entry rules' : 'Exit rules'}
        subtitle={isEntry ? 'Opens a long position at the next bar open' : 'Closes the position early, alongside the risk controls'}
        action={
          <div className="flex items-center gap-2">
            <div className="flex rounded-lg border border-white/10 bg-ink-950/60 p-0.5 text-[11px] font-bold">
              {(['AND', 'OR'] as const).map((op) => (
                <button key={op} onClick={() => onChange((g) => ({ ...g, operator: op }))} className={cn('relative rounded-md px-2.5 py-1 transition-colors', group.operator === op ? 'text-white' : 'text-slate-500 hover:text-slate-300')}>
                  {group.operator === op && <motion.span layoutId={`op-${kind}`} className={cn('absolute inset-0 rounded-md', isEntry ? 'bg-teal-500/25' : 'bg-rose-500/25')} />}
                  <span className="relative">{op === 'AND' ? 'ALL' : 'ANY'}</span>
                </button>
              ))}
            </div>
            <Button size="sm" variant="secondary" onClick={add} icon={<Plus className="h-3.5 w-3.5" />}>
              Rule
            </Button>
          </div>
        }
      />

      <div className="space-y-3">
        <AnimatePresence initial={false}>
          {group.conditions.map((c, idx) => (
            <motion.div
              key={idx}
              layout
              initial={{ opacity: 0, y: -8, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, x: 30, transition: { duration: 0.2 } }}
              className="relative"
            >
              {idx > 0 && (
                <div className="mb-3 flex items-center gap-3">
                  <div className="h-px flex-1 bg-white/[0.06]" />
                  <span className={cn('rounded-full px-2 py-0.5 text-[10px] font-bold tracking-widest', isEntry ? 'bg-teal-500/10 text-teal-300' : 'bg-rose-500/10 text-rose-300')}>
                    {group.operator === 'AND' ? 'AND' : 'OR'}
                  </span>
                  <div className="h-px flex-1 bg-white/[0.06]" />
                </div>
              )}
              <div className={cn('rounded-2xl border bg-ink-950/50 p-4', isEntry ? 'border-teal-400/15' : 'border-rose-400/15')}>
                <div className="flex flex-wrap items-center gap-2">
                  <OperandEditor value={c.left} onChange={(o) => setCond(idx, { ...c, left: o })} allowConstant={false} />
                  <select
                    aria-label="Operator"
                    value={c.operator}
                    onChange={(e) => setCond(idx, { ...c, operator: e.target.value })}
                    className="rounded-lg border border-brand-400/30 bg-brand-500/15 px-2.5 py-2 font-mono text-xs font-semibold text-brand-200 outline-none"
                  >
                    {OPERATORS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.symbol} {o.label}
                      </option>
                    ))}
                  </select>
                  <OperandEditor value={c.right} onChange={(o) => setCond(idx, { ...c, right: o })} allowConstant />
                  <button onClick={() => remove(idx)} aria-label="Remove rule" className="ml-auto rounded-lg p-2 text-slate-500 transition hover:bg-rose-500/10 hover:text-rose-300">
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
                <div className="mt-3 flex items-center gap-2 text-xs text-slate-400">
                  <GitBranch className="h-3.5 w-3.5 text-slate-500" />
                  <span className="italic">{describeCondition(c)}</span>
                </div>
              </div>
            </motion.div>
          ))}
        </AnimatePresence>

        {group.conditions.length === 0 && (
          <div className="rounded-2xl border border-dashed border-white/10 px-6 py-8 text-center text-sm text-slate-500">
            {isEntry ? (
              'Add at least one entry rule.'
            ) : (
              <span className="inline-flex items-center gap-2">
                <Scale className="h-4 w-4" /> No exit rules: positions close via stop loss, target, trailing stop or square-off.
              </span>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}

function OperandEditor({ value, onChange, allowConstant }: { value: Operand; onChange: (o: Operand) => void; allowConstant: boolean }) {
  const spec = useMemo(() => INDICATORS.find((i) => i.name === value.name), [value.name]);
  const typeColors: Record<string, string> = { indicator: 'text-sky-300', price: 'text-amber-300', constant: 'text-fuchsia-300' };

  return (
    <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-white/[0.08] bg-ink-900/80 p-1.5">
      <select
        aria-label="Operand type"
        value={value.type}
        onChange={(e) => onChange(defaultOperand(e.target.value as Operand['type']))}
        className={cn('rounded-md bg-transparent px-1.5 py-1 text-[11px] font-bold uppercase tracking-wide outline-none', typeColors[value.type])}
      >
        <option value="indicator">Indicator</option>
        <option value="price">Price</option>
        {allowConstant && <option value="constant">Value</option>}
      </select>

      {value.type === 'indicator' && (
        <>
          <select aria-label="Indicator" value={value.name} onChange={(e) => onChange(defaultIndicator(e.target.value))} className="rounded-md bg-white/[0.06] px-2 py-1 text-xs font-semibold text-white outline-none">
            {INDICATORS.map((i) => (
              <option key={i.name} value={i.name}>
                {i.label}
              </option>
            ))}
          </select>
          {spec?.selector && (
            <select
              aria-label={spec.selector.key}
              value={String(value.parameters?.[spec.selector.key] ?? spec.selector.default)}
              onChange={(e) => onChange({ ...value, parameters: { ...value.parameters, [spec.selector!.key]: e.target.value } })}
              className="rounded-md bg-white/[0.06] px-2 py-1 text-xs text-slate-200 outline-none"
            >
              {spec.selector.options.map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>
          )}
          {spec?.params.map((p) => (
            <label key={p.key} className="flex items-center gap-1 rounded-md bg-white/[0.04] pl-2 text-[10px] text-slate-500">
              {p.label}
              <input
                type="number"
                min={p.step ? 0.1 : 1}
                step={p.step || 1}
                value={Number(value.parameters?.[p.key] ?? p.default)}
                onChange={(e) => {
                  const n = p.step ? parseFloat(e.target.value) : parseInt(e.target.value, 10);
                  onChange({ ...value, parameters: { ...value.parameters, [p.key]: Number.isNaN(n) ? 0 : n } });
                }}
                className="w-12 rounded-md bg-transparent px-1 py-1 text-xs text-white outline-none tabular"
              />
            </label>
          ))}
        </>
      )}

      {value.type === 'price' && (
        <select aria-label="Price field" value={value.field} onChange={(e) => onChange({ type: 'price', field: e.target.value })} className="rounded-md bg-white/[0.06] px-2 py-1 text-xs font-semibold uppercase text-white outline-none">
          {PRICE_FIELDS.map((f) => (
            <option key={f} value={f}>
              {f}
            </option>
          ))}
        </select>
      )}

      {value.type === 'constant' && (
        <input
          type="number"
          aria-label="Value"
          value={value.value ?? 0}
          onChange={(e) => onChange({ type: 'constant', value: parseFloat(e.target.value) || 0 })}
          className="w-20 rounded-md bg-white/[0.06] px-2 py-1 text-xs text-white outline-none tabular"
        />
      )}
    </div>
  );
}
