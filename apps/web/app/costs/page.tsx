'use client';

import React, { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { Calculator, Receipt } from 'lucide-react';
import { api, CostProfileDTO, CostProfileVersionDTO } from '../../lib/api';
import { RequireAuth } from '../../lib/auth';
import { humanize, inr } from '../../lib/format';
import { Card, EmptyState, Field, PageTransition, Pill, SectionTitle, Skeleton } from '../../components/ui';

const ratePct = (r: number) => `${(r * 100).toFixed(r * 100 < 0.01 ? 5 : 4).replace(/0+$/, '').replace(/\.$/, '')}%`;

/** Mirrors the backend TransactionCostEngine so users can sanity-check a round trip before running. */
function estimate(v: CostProfileVersionDTO, price: number, qty: number) {
  const leg = (side: 'BUY' | 'SELL') => {
    const turnover = price * qty;
    const brokerage =
      v.brokerage_model === 'FLAT_PER_ORDER' ? v.brokerage_flat : v.brokerage_model === 'PERCENTAGE' ? turnover * v.brokerage_rate : Math.min(turnover * v.brokerage_rate, v.brokerage_cap);
    const stt = turnover * (side === 'BUY' ? v.stt_buy_rate : v.stt_sell_rate);
    const exchange = turnover * v.exchange_charge_rate;
    const sebi = turnover * v.sebi_fee_rate;
    const stamp = side === 'BUY' ? turnover * v.stamp_duty_rate : 0;
    const gst = (brokerage + exchange + sebi) * v.gst_rate;
    return { brokerage, stt, exchange, sebi, stamp, gst, total: brokerage + stt + exchange + sebi + stamp + gst };
  };
  const b = leg('BUY');
  const s = leg('SELL');
  return { buy: b, sell: s, total: b.total + s.total, breakeven: (b.total + s.total) / qty };
}

function CostsPage() {
  const [profiles, setProfiles] = useState<CostProfileDTO[] | null>(null);
  const [price, setPrice] = useState(22000);
  const [qty, setQty] = useState(50);

  useEffect(() => {
    api.costProfiles().then(setProfiles).catch(() => setProfiles([]));
  }, []);

  return (
    <PageTransition>
      <div className="space-y-6">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-white">Transaction cost profiles</h1>
          <p className="mt-1 text-sm text-slate-400">Versioned, effective-dated Indian charge schedules applied to every simulated fill.</p>
        </div>

        <Card className="p-6">
          <SectionTitle icon={<Calculator className="h-4 w-4" />} title="Round-trip calculator" subtitle="Buy then sell the same quantity at the same price" />
          <div className="grid max-w-md grid-cols-2 gap-4">
            <Field label="Price (₹)">
              <input type="number" className="input tabular" value={price} min={0} onChange={(e) => setPrice(Number(e.target.value))} />
            </Field>
            <Field label="Quantity">
              <input type="number" className="input tabular" value={qty} min={1} onChange={(e) => setQty(Number(e.target.value))} />
            </Field>
          </div>
        </Card>

        {!profiles ? (
          <div className="grid gap-4 lg:grid-cols-3">
            {Array.from({ length: 3 }).map((_, i) => (
              <Skeleton key={i} className="h-96" />
            ))}
          </div>
        ) : profiles.length === 0 ? (
          <Card>
            <EmptyState icon={<Receipt className="h-7 w-7" />} title="No cost profiles" body="Restart the API. Default NSE profiles are seeded on startup." />
          </Card>
        ) : (
          <div className="grid gap-4 lg:grid-cols-3">
            {profiles.map((p, i) =>
              p.versions.map((v) => {
                const est = qty > 0 && price > 0 ? estimate(v, price, qty) : null;
                return (
                  <motion.div key={v.id} initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.08 }}>
                    <Card hover className="h-full p-6">
                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <h3 className="font-semibold text-white">{p.name}</h3>
                          <p className="mt-1 text-xs text-slate-400">{p.description}</p>
                        </div>
                        <Pill>v{v.version}</Pill>
                      </div>
                      <div className="mt-3 flex flex-wrap gap-1.5">
                        <Pill className="text-sky-300">{humanize(v.asset_class)}</Pill>
                        <Pill>
                          {v.effective_from} → {v.effective_to}
                        </Pill>
                      </div>
                      <dl className="mt-5 space-y-2 text-sm">
                        {[
                          ['Brokerage', v.brokerage_model === 'FLAT_PER_ORDER' ? `₹${v.brokerage_flat} / order` : v.brokerage_model === 'PERCENTAGE' ? ratePct(v.brokerage_rate) : `${ratePct(v.brokerage_rate)} cap ₹${v.brokerage_cap}`],
                          ['STT buy / sell', `${ratePct(v.stt_buy_rate)} / ${ratePct(v.stt_sell_rate)}`],
                          ['Exchange turnover', ratePct(v.exchange_charge_rate)],
                          ['SEBI fee', ratePct(v.sebi_fee_rate)],
                          ['Stamp duty (buy)', ratePct(v.stamp_duty_rate)],
                          ['GST', `${(v.gst_rate * 100).toFixed(0)}% on brokerage + fees`],
                        ].map(([k, val]) => (
                          <div key={k} className="flex justify-between gap-4 border-b border-white/[0.04] pb-2">
                            <dt className="text-slate-400">{k}</dt>
                            <dd className="tabular text-right text-slate-100">{val}</dd>
                          </div>
                        ))}
                      </dl>
                      {est && (
                        <div className="mt-5 rounded-xl border border-amber-400/20 bg-amber-500/[0.06] p-4">
                          <div className="flex items-baseline justify-between">
                            <span className="label text-amber-200/80">Round trip</span>
                            <span className="tabular text-xl font-bold text-amber-100">{inr(est.total)}</span>
                          </div>
                          <div className="mt-1 text-xs text-slate-400">
                            Break-even move <span className="tabular text-slate-200">₹{est.breakeven.toFixed(2)}</span> per unit ({((est.breakeven / price) * 100).toFixed(3)}%)
                          </div>
                        </div>
                      )}
                    </Card>
                  </motion.div>
                );
              })
            )}
          </div>
        )}
      </div>
    </PageTransition>
  );
}

export default function Page() {
  return (
    <RequireAuth>
      <CostsPage />
    </RequireAuth>
  );
}
