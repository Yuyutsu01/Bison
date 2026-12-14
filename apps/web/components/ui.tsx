'use client';

import React, { createContext, useCallback, useContext, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, animate, motion, useInView, useMotionValue, useTransform } from 'framer-motion';
import { AlertTriangle, CheckCircle2, Info, Loader2, X, XCircle } from 'lucide-react';
import { cn } from '../lib/format';

// ------------------------------------------------------------------ Motion presets

export const fadeUp = {
  hidden: { opacity: 0, y: 16 },
  show: { opacity: 1, y: 0, transition: { duration: 0.5, ease: [0.22, 1, 0.36, 1] } },
};

export const stagger = (delay = 0.06) => ({
  hidden: {},
  show: { transition: { staggerChildren: delay } },
});

export function Reveal({ children, className, delay = 0 }: { children: React.ReactNode; className?: string; delay?: number }) {
  return (
    <motion.div
      className={className}
      initial={{ opacity: 0, y: 18 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: '-40px' }}
      transition={{ duration: 0.55, delay, ease: [0.22, 1, 0.36, 1] }}
    >
      {children}
    </motion.div>
  );
}

export function PageTransition({ children }: { children: React.ReactNode }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
    >
      {children}
    </motion.div>
  );
}

// ------------------------------------------------------------------ Button

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'success';

const buttonStyles: Record<ButtonVariant, string> = {
  primary:
    'text-white bg-gradient-to-r from-brand-600 via-indigo-500 to-teal-500 bg-[length:200%_auto] hover:bg-right shadow-glow',
  secondary: 'text-slate-100 bg-white/[0.06] hover:bg-white/[0.1] border border-white/10',
  ghost: 'text-slate-300 hover:text-white hover:bg-white/[0.06]',
  danger: 'text-rose-200 bg-rose-500/10 hover:bg-rose-500/20 border border-rose-400/25',
  success: 'text-emerald-100 bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-400/30',
};

export interface ButtonProps extends Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, 'onAnimationStart' | 'onDrag' | 'onDragStart' | 'onDragEnd'> {
  variant?: ButtonVariant;
  size?: 'sm' | 'md' | 'lg';
  loading?: boolean;
  icon?: React.ReactNode;
}

export function Button({ variant = 'primary', size = 'md', loading, icon, children, className, disabled, ...rest }: ButtonProps) {
  const sizes = { sm: 'px-3 py-1.5 text-xs gap-1.5 rounded-lg', md: 'px-4 py-2.5 text-sm gap-2 rounded-xl', lg: 'px-6 py-3.5 text-base gap-2.5 rounded-2xl' };
  return (
    <motion.button
      whileHover={disabled || loading ? undefined : { y: -1 }}
      whileTap={disabled || loading ? undefined : { scale: 0.97 }}
      transition={{ type: 'spring', stiffness: 400, damping: 25 }}
      className={cn(
        'relative inline-flex items-center justify-center font-semibold transition-[background,box-shadow,color] duration-300 disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/30',
        sizes[size],
        buttonStyles[variant],
        className
      )}
      disabled={disabled || loading}
      {...(rest as any)}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : icon}
      {children}
    </motion.button>
  );
}

// ------------------------------------------------------------------ Card with cursor spotlight

export function Card({
  children,
  className,
  spotlight = true,
  hover = false,
  ...rest
}: React.HTMLAttributes<HTMLDivElement> & { spotlight?: boolean; hover?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const onMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!spotlight || !ref.current) return;
    const r = ref.current.getBoundingClientRect();
    ref.current.style.setProperty('--x', `${e.clientX - r.left}px`);
    ref.current.style.setProperty('--y', `${e.clientY - r.top}px`);
  };
  return (
    <div
      ref={ref}
      onMouseMove={onMove}
      className={cn(
        'glass group overflow-hidden',
        hover && 'transition duration-300 hover:-translate-y-0.5 hover:border-brand-400/30 hover:shadow-glow',
        className
      )}
      {...rest}
    >
      {spotlight && (
        <div className="spotlight pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-500 group-hover:opacity-100" />
      )}
      <div className="relative">{children}</div>
    </div>
  );
}

export function SectionTitle({ icon, title, subtitle, action }: { icon?: React.ReactNode; title: string; subtitle?: string; action?: React.ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="flex items-center gap-3">
        {icon && (
          <div className="grid h-9 w-9 place-items-center rounded-xl border border-white/10 bg-gradient-to-br from-brand-500/20 to-teal-500/10 text-brand-300">
            {icon}
          </div>
        )}
        <div>
          <h2 className="text-base font-semibold text-white">{title}</h2>
          {subtitle && <p className="text-xs text-slate-400">{subtitle}</p>}
        </div>
      </div>
      {action}
    </div>
  );
}

// ------------------------------------------------------------------ Badges

const STATUS_STYLES: Record<string, { cls: string; dot: string; label?: string }> = {
  COMPLETED: { cls: 'bg-emerald-500/10 text-emerald-300 border-emerald-400/25', dot: 'bg-emerald-400' },
  RUNNING: { cls: 'bg-sky-500/10 text-sky-300 border-sky-400/25', dot: 'bg-sky-400' },
  QUEUED: { cls: 'bg-amber-500/10 text-amber-300 border-amber-400/25', dot: 'bg-amber-400' },
  CANCELLING: { cls: 'bg-amber-500/10 text-amber-300 border-amber-400/25', dot: 'bg-amber-400' },
  CANCELLED: { cls: 'bg-slate-500/10 text-slate-300 border-slate-400/20', dot: 'bg-slate-400' },
  FAILED: { cls: 'bg-rose-500/10 text-rose-300 border-rose-400/25', dot: 'bg-rose-400' },
};

export function StatusBadge({ status }: { status: string }) {
  const s = STATUS_STYLES[status] || STATUS_STYLES.QUEUED;
  const live = ['RUNNING', 'QUEUED', 'CANCELLING'].includes(status);
  return (
    <span className={cn('inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-wide', s.cls)}>
      <span className="relative flex h-1.5 w-1.5">
        {live && <span className={cn('absolute inline-flex h-full w-full animate-pulse-ring rounded-full', s.dot)} />}
        <span className={cn('relative inline-flex h-1.5 w-1.5 rounded-full', s.dot)} />
      </span>
      {status}
    </span>
  );
}

export function Pill({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-[11px] text-slate-300', className)}>
      {children}
    </span>
  );
}

// ------------------------------------------------------------------ Animated number

export function AnimatedNumber({
  value,
  format,
  duration = 1.1,
  className,
}: {
  value: number;
  format: (v: number) => string;
  duration?: number;
  className?: string;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true });
  const mv = useMotionValue(0);
  const text = useTransform(mv, (v) => format(v));
  useEffect(() => {
    if (!inView) return;
    const controls = animate(mv, value, { duration, ease: [0.16, 1, 0.3, 1] });
    return () => controls.stop();
  }, [inView, value, duration, mv]);
  return (
    <motion.span ref={ref} className={cn('tabular', className)}>
      {text}
    </motion.span>
  );
}

// ------------------------------------------------------------------ Progress ring

export function ProgressRing({ value, size = 140, stroke = 10 }: { value: number; size?: number; stroke?: number }) {
  const id = useId();
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const clamped = Math.max(0, Math.min(100, value));
  return (
    <div className="relative" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <defs>
          <linearGradient id={`ring-${id}`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#818cf8" />
            <stop offset="100%" stopColor="#2dd4bf" />
          </linearGradient>
        </defs>
        <circle cx={size / 2} cy={size / 2} r={r} stroke="rgba(255,255,255,0.07)" strokeWidth={stroke} fill="none" />
        <motion.circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          stroke={`url(#ring-${id})`}
          strokeWidth={stroke}
          strokeLinecap="round"
          fill="none"
          strokeDasharray={c}
          initial={{ strokeDashoffset: c }}
          animate={{ strokeDashoffset: c - (clamped / 100) * c }}
          transition={{ duration: 0.6, ease: 'easeOut' }}
        />
      </svg>
      <div className="absolute inset-0 grid place-items-center">
        <div className="text-center">
          <div className="tabular text-3xl font-bold text-white">{Math.round(clamped)}%</div>
          <div className="text-[10px] uppercase tracking-widest text-slate-400">progress</div>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Skeleton / Empty / Spinner

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('skeleton', className)} />;
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn('h-5 w-5 animate-spin text-brand-300', className)} />;
}

export function EmptyState({ icon, title, body, action }: { icon: React.ReactNode; title: string; body?: string; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      <motion.div
        initial={{ scale: 0.8, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        className="mb-4 grid h-16 w-16 animate-float place-items-center rounded-2xl border border-white/10 bg-gradient-to-br from-brand-500/20 to-teal-500/10 text-brand-300"
      >
        {icon}
      </motion.div>
      <h3 className="text-base font-semibold text-white">{title}</h3>
      {body && <p className="mt-1 max-w-sm text-sm text-slate-400">{body}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

// ------------------------------------------------------------------ Modal / Drawer

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  children,
  side = false,
  wide = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
  side?: boolean;
  wide?: boolean;
}) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      window.removeEventListener('keydown', onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [open, onClose]);

  // Portal to <body>: transformed ancestors (page transitions) would otherwise trap `position: fixed`.
  if (!mounted) return null;
  return createPortal(
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-[60]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onClose} />
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label={title}
            className={cn(
              'glass absolute overflow-y-auto border-white/10 bg-ink-900/95 p-6',
              side
                ? 'right-0 top-0 h-full w-full max-w-xl rounded-none rounded-l-3xl'
                : cn('left-1/2 top-1/2 max-h-[90vh] w-[calc(100%-2rem)] -translate-x-1/2 -translate-y-1/2 rounded-3xl', wide ? 'max-w-3xl' : 'max-w-lg')
            )}
            initial={side ? { x: '100%' } : { opacity: 0, scale: 0.95, y: '-46%', x: '-50%' }}
            animate={side ? { x: 0 } : { opacity: 1, scale: 1, y: '-50%', x: '-50%' }}
            exit={side ? { x: '100%' } : { opacity: 0, scale: 0.95, y: '-46%', x: '-50%' }}
            transition={{ type: 'spring', stiffness: 320, damping: 32 }}
          >
            <div className="mb-5 flex items-start justify-between gap-4">
              <div>
                <h3 className="text-lg font-semibold text-white">{title}</h3>
                {subtitle && <p className="mt-0.5 text-xs text-slate-400">{subtitle}</p>}
              </div>
              <button onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-slate-400 transition hover:bg-white/10 hover:text-white">
                <X className="h-5 w-5" />
              </button>
            </div>
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body
  );
}

// ------------------------------------------------------------------ Tabs with animated indicator

export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
  layoutId,
}: {
  tabs: { id: T; label: string; count?: number }[];
  value: T;
  onChange: (v: T) => void;
  layoutId: string;
}) {
  return (
    <div className="inline-flex flex-wrap gap-1 rounded-xl border border-white/10 bg-ink-950/60 p-1">
      {tabs.map((t) => (
        <button
          key={t.id}
          onClick={() => onChange(t.id)}
          className={cn('relative rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors', value === t.id ? 'text-white' : 'text-slate-400 hover:text-slate-200')}
        >
          {value === t.id && (
            <motion.span layoutId={layoutId} className="absolute inset-0 rounded-lg bg-gradient-to-r from-brand-500/40 to-teal-500/25 ring-1 ring-white/10" transition={{ type: 'spring', stiffness: 400, damping: 32 }} />
          )}
          <span className="relative flex items-center gap-1.5">
            {t.label}
            {t.count !== undefined && <span className="rounded bg-white/10 px-1.5 text-[10px] tabular">{t.count}</span>}
          </span>
        </button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ Toasts

type ToastKind = 'success' | 'error' | 'info' | 'warning';
interface Toast {
  id: number;
  kind: ToastKind;
  title: string;
  body?: string;
}

const ToastContext = createContext<(kind: ToastKind, title: string, body?: string) => void>(() => {});

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((kind: ToastKind, title: string, body?: string) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, kind, title, body }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4800);
  }, []);
  const icons = {
    success: <CheckCircle2 className="h-5 w-5 text-emerald-300" />,
    error: <XCircle className="h-5 w-5 text-rose-300" />,
    info: <Info className="h-5 w-5 text-sky-300" />,
    warning: <AlertTriangle className="h-5 w-5 text-amber-300" />,
  };
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed bottom-5 right-5 z-[80] flex w-[min(380px,calc(100vw-2.5rem))] flex-col gap-2">
        <AnimatePresence>
          {toasts.map((t) => (
            <motion.div
              key={t.id}
              layout
              initial={{ opacity: 0, x: 40, scale: 0.96 }}
              animate={{ opacity: 1, x: 0, scale: 1 }}
              exit={{ opacity: 0, x: 40, scale: 0.96 }}
              className="glass pointer-events-auto flex items-start gap-3 bg-ink-850/95 p-4"
              role="status"
            >
              {icons[t.kind]}
              <div className="min-w-0 flex-1">
                <div className="text-sm font-semibold text-white">{t.title}</div>
                {t.body && <div className="mt-0.5 text-xs text-slate-400">{t.body}</div>}
              </div>
              <button onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))} className="text-slate-500 hover:text-white" aria-label="Dismiss">
                <X className="h-4 w-4" />
              </button>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);

// ------------------------------------------------------------------ Form field

export function Field({ label, hint, children, className }: { label: string; hint?: string; children: React.ReactNode; className?: string }) {
  return (
    <label className={cn('block', className)}>
      <span className="label">{label}</span>
      <div className="mt-1.5">{children}</div>
      {hint && <span className="mt-1 block text-[11px] text-slate-500">{hint}</span>}
    </label>
  );
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button type="button" role="switch" aria-checked={checked} onClick={() => onChange(!checked)} className="flex items-center gap-3 text-sm text-slate-300">
      <span className={cn('relative h-6 w-11 rounded-full transition-colors', checked ? 'bg-gradient-to-r from-brand-500 to-teal-500' : 'bg-white/10')}>
        <motion.span layout transition={{ type: 'spring', stiffness: 500, damping: 30 }} className={cn('absolute top-0.5 h-5 w-5 rounded-full bg-white shadow', checked ? 'left-[22px]' : 'left-0.5')} />
      </span>
      {label}
    </button>
  );
}
