'use client';

import React, { useEffect, useState } from 'react';
import { api } from '../lib/api';
import { cn, num } from '../lib/format';

interface Quote {
  symbol: string;
  last: number;
  change: number;
}

/** Infinite marquee of instrument last-close and day change, from the backtest datasets. */
export default function Ticker() {
  const [quotes, setQuotes] = useState<Quote[]>([]);

  useEffect(() => {
    let alive = true;
    api
      .instruments()
      .then((list) =>
        Promise.all(
          list.map(async (i) => {
            const c = await api.candles(i.symbol, '1d', 2);
            if (c.length < 2) return null;
            const last = c[c.length - 1].close;
            const prev = c[c.length - 2].close;
            return { symbol: i.symbol, last, change: ((last - prev) / prev) * 100 };
          })
        )
      )
      .then((qs) => alive && setQuotes(qs.filter(Boolean) as Quote[]))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  if (!quotes.length) return <div className="h-11" />;
  const row = [...quotes, ...quotes];

  return (
    <div className="relative overflow-hidden rounded-2xl border border-white/[0.06] bg-ink-900/40 py-3 backdrop-blur [mask-image:linear-gradient(90deg,transparent,#000_8%,#000_92%,transparent)]">
      <div className="flex w-max animate-marquee gap-10 hover:[animation-play-state:paused]">
        {row.map((q, i) => (
          <div key={`${q.symbol}-${i}`} className="flex items-center gap-2.5 text-sm">
            <span className="font-semibold text-slate-200">{q.symbol}</span>
            <span className="tabular text-slate-400">{num(q.last)}</span>
            <span className={cn('tabular text-xs font-semibold', q.change >= 0 ? 'text-teal-300' : 'text-rose-300')}>
              {q.change >= 0 ? '▲' : '▼'} {Math.abs(q.change).toFixed(2)}%
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
