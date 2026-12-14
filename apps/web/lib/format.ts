const inrFmt = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2, minimumFractionDigits: 2 });
const inrCompactFmt = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });

export function inr(v: number | null | undefined, opts: { sign?: boolean; compact?: boolean } = {}): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  const abs = Math.abs(v);
  let body: string;
  if (opts.compact && abs >= 1e7) body = `${(abs / 1e7).toFixed(2)} Cr`;
  else if (opts.compact && abs >= 1e5) body = `${(abs / 1e5).toFixed(2)} L`;
  else if (opts.compact) body = inrCompactFmt.format(abs);
  else body = inrFmt.format(abs);
  const sign = v < 0 ? '−' : opts.sign && v > 0 ? '+' : '';
  return `${sign}₹${body}`;
}

export function num(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return v.toLocaleString('en-IN', { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

export function pct(v: number | null | undefined, opts: { sign?: boolean; digits?: number } = {}): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  const sign = v < 0 ? '−' : opts.sign && v > 0 ? '+' : '';
  return `${sign}${Math.abs(v).toFixed(opts.digits ?? 2)}%`;
}

export function shortTime(ts?: string | null): string {
  if (!ts) return '—';
  // Fixture timestamps are "YYYY-MM-DD HH:MM:SS"
  const [d, t] = ts.split(' ');
  if (!t) return ts;
  const [, m, day] = d.split('-');
  return `${day}/${m} ${t.slice(0, 5)}`;
}

export function relativeTime(iso?: string | null): string {
  if (!iso) return '—';
  const then = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`).getTime();
  const diff = (Date.now() - then) / 1000;
  if (diff < 45) return 'just now';
  if (diff < 3600) return `${Math.round(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.round(diff / 3600)}h ago`;
  if (diff < 86400 * 30) return `${Math.round(diff / 86400)}d ago`;
  return new Date(then).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
}

export function humanize(s?: string | null): string {
  if (!s) return '—';
  return s
    .toLowerCase()
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

/** "EMA_period=20" -> "EMA(20)", "BB_band=lower_period=20_std_dev=2" -> "BB lower(20, 2)" */
export function indicatorLabel(key: string): string {
  const [name, ...rest] = key.split('_');
  const params: Record<string, string> = {};
  const joined = rest.join('_');
  joined.replace(/([a-z_]+)=([^_]+)/g, (_m, k, v) => {
    params[k.replace(/^_/, '')] = v;
    return '';
  });
  const sel = params.band || params.output;
  const nums = Object.entries(params)
    .filter(([k]) => k !== 'band' && k !== 'output')
    .map(([, v]) => v);
  return `${name}${sel ? ` ${sel}` : ''}${nums.length ? `(${nums.join(', ')})` : ''}`;
}

export function cn(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ');
}
