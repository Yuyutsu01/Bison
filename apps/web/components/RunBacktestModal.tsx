'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Play, Rocket } from 'lucide-react';
import { api, apiError, CostProfileDTO } from '../lib/api';
import { defaultRange } from '../lib/dateRange';
import { inr } from '../lib/format';
import { Button, Field, Modal, useToast } from './ui';

export default function RunBacktestModal({
  open,
  onClose,
  strategyId,
  strategyName,
  version,
}: {
  open: boolean;
  onClose: () => void;
  strategyId: string | null;
  strategyName?: string;
  version?: number;
}) {
  const router = useRouter();
  const toast = useToast();
  const [capital, setCapital] = useState(1500000);
  const [slipType, setSlipType] = useState<'ZERO' | 'PERCENTAGE' | 'FIXED_POINTS'>('PERCENTAGE');
  const [slipValue, setSlipValue] = useState(0.05);
  const [profiles, setProfiles] = useState<CostProfileDTO[]>([]);
  const [costVersion, setCostVersion] = useState<string>('DEFAULT_EQUITY_INTRADAY_V1');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [range, setRange] = useState<{ start: string; end: string } | null>(null);
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [coverageState, setCoverageState] = useState<'loading' | 'ready' | 'none'>('loading');

  useEffect(() => {
    if (!open || !strategyId) return;
    let cancelled = false;
    setCoverageState('loading');
    setRange(null);
    api
      .strategy(strategyId)
      .then((s) => api.coverage(s.dsl.instrument.symbol).then((cov) => defaultRange(cov, s.dsl.instrument.timeframe)))
      .catch(() => null)
      .then((r) => {
        if (cancelled) return;
        setRange(r);
        setStartDate(r?.start ?? '');
        setEndDate(r?.end ?? '');
        setCoverageState(r ? 'ready' : 'none');
      });
    return () => {
      cancelled = true;
    };
  }, [open, strategyId]);

  useEffect(() => {
    if (!open) return;
    setError('');
    api.costProfiles().then(setProfiles).catch(() => setProfiles([]));
  }, [open]);

  const submit = async () => {
    if (!strategyId) return;
    setSubmitting(true);
    setError('');
    try {
      const run = await api.runBacktest({
        strategy_id: strategyId,
        version,
        initial_capital: capital,
        slippage_type: slipType,
        // UI collects percentage slippage in %, the API expects a fraction.
        slippage_value: slipType === 'PERCENTAGE' ? slipValue / 100 : slipType === 'ZERO' ? 0 : slipValue,
        cost_profile_version_id: costVersion || null,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
      });
      toast('success', 'Backtest queued', `${strategyName || 'Strategy'} is running on the simulation engine.`);
      onClose();
      router.push(`/backtests/${run.id}`);
    } catch (err) {
      setError(apiError(err, 'Could not start the backtest.'));
      setSubmitting(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title="Launch backtest" subtitle={strategyName ? `${strategyName}${version ? ` · v${version}` : ''}` : undefined}>
      <div className="space-y-5">
        <Field label="Initial capital (₹)" hint={inr(capital, { compact: true })}>
          <input type="number" min={1000} step={10000} className="input tabular" value={capital} onChange={(e) => setCapital(Number(e.target.value))} />
        </Field>

        <div className="grid grid-cols-2 gap-3">
          <Field label="Start date">
            <input type="date" className="input tabular" value={startDate} min={range?.start} max={endDate || range?.end} disabled={coverageState !== 'ready'} onChange={(e) => setStartDate(e.target.value)} />
          </Field>
          <Field label="End date">
            <input type="date" className="input tabular" value={endDate} min={startDate || range?.start} max={range?.end} disabled={coverageState !== 'ready'} onChange={(e) => setEndDate(e.target.value)} />
          </Field>
        </div>
        {coverageState === 'none' && (
          <div className="rounded-xl border border-amber-400/25 bg-amber-500/10 px-4 py-3 text-sm text-amber-200">
            No data for this timeframe yet — run the data download
          </div>
        )}

        <div className="grid grid-cols-2 gap-3">
          <Field label="Slippage model">
            <select className="input" value={slipType} onChange={(e) => setSlipType(e.target.value as any)}>
              <option value="ZERO">None</option>
              <option value="PERCENTAGE">Percentage</option>
              <option value="FIXED_POINTS">Fixed points</option>
            </select>
          </Field>
          <Field label={slipType === 'PERCENTAGE' ? 'Slippage (%)' : slipType === 'FIXED_POINTS' ? 'Slippage (points)' : 'Slippage'}>
            <input
              type="number"
              min={0}
              step={slipType === 'PERCENTAGE' ? 0.01 : 0.05}
              max={slipType === 'PERCENTAGE' ? 5 : undefined}
              disabled={slipType === 'ZERO'}
              className="input tabular disabled:opacity-40"
              value={slipType === 'ZERO' ? 0 : slipValue}
              onChange={(e) => setSlipValue(Number(e.target.value))}
            />
          </Field>
        </div>

        <Field label="Transaction cost profile" hint="Brokerage, STT, exchange, SEBI, stamp duty and 18% GST are applied to every fill.">
          <select className="input" value={costVersion} onChange={(e) => setCostVersion(e.target.value)}>
            {profiles.length === 0 && <option value="DEFAULT_EQUITY_INTRADAY_V1">NSE Equity Intraday (default)</option>}
            {profiles.map((p) =>
              p.versions.map((v) => (
                <option key={v.id} value={v.id}>
                  {p.name} · v{v.version}
                </option>
              ))
            )}
          </select>
        </Field>

        {error && <div className="rounded-xl border border-rose-400/25 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">{error}</div>}

        <div className="flex items-center justify-between gap-3 border-t border-white/[0.06] pt-5">
          <p className="text-xs text-slate-500">Orders fill at the next bar&apos;s open: no look-ahead.</p>
          <Button onClick={submit} loading={submitting} icon={<Rocket className="h-4 w-4" />} disabled={!strategyId || capital <= 0 || coverageState !== 'ready' || !startDate || !endDate || startDate > endDate}>
            Run simulation
          </Button>
        </div>
      </div>
    </Modal>
  );
}

export function RunButton({ onClick, size = 'sm' }: { onClick: () => void; size?: 'sm' | 'md' }) {
  return (
    <Button size={size} onClick={onClick} icon={<Play className="h-3.5 w-3.5 fill-current" />}>
      Run
    </Button>
  );
}
