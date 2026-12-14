'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { AnimatePresence, motion } from 'framer-motion';
import { Activity, BarChart3, Cpu, Layers, LogOut, Menu, Receipt, Sparkles, X } from 'lucide-react';
import { AuthProvider, useAuth } from '../lib/auth';
import { ToastProvider } from './ui';
import { cn } from '../lib/format';

export function AuroraBackground() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="absolute inset-0 bg-ink-950" />
      <div className="absolute -left-40 -top-40 h-[38rem] w-[38rem] animate-aurora rounded-full bg-brand-600/25 blur-[120px]" />
      <div className="absolute -right-32 top-20 h-[30rem] w-[30rem] animate-aurora rounded-full bg-teal-500/15 blur-[120px] [animation-delay:-6s]" />
      <div className="absolute bottom-[-12rem] left-1/3 h-[34rem] w-[34rem] animate-aurora rounded-full bg-fuchsia-600/10 blur-[140px] [animation-delay:-12s]" />
      <div className="bg-grid absolute inset-0" />
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_bottom,transparent_40%,rgba(5,7,13,0.9))]" />
    </div>
  );
}

const NAV = [
  { href: '/', label: 'Dashboard', icon: BarChart3, match: (p: string) => p === '/' },
  { href: '/strategies', label: 'Strategies', icon: Layers, match: (p: string) => p.startsWith('/strategies') },
  { href: '/builder', label: 'Builder', icon: Cpu, match: (p: string) => p.startsWith('/builder') },
  { href: '/backtests', label: 'Backtests', icon: Activity, match: (p: string) => p.startsWith('/backtests') },
  { href: '/costs', label: 'Costs', icon: Receipt, match: (p: string) => p.startsWith('/costs') },
];

export function Logo() {
  return (
    <Link href="/" className="group flex items-center gap-2.5">
      <div className="relative grid h-9 w-9 place-items-center overflow-hidden rounded-xl bg-gradient-to-br from-brand-500 via-indigo-500 to-teal-400 shadow-glow transition-transform duration-300 group-hover:rotate-6 group-hover:scale-105">
        <svg viewBox="0 0 24 24" className="h-5 w-5 text-white" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          <path d="M3 17l5-6 4 4 8-9" />
          <path d="M15 6h5v5" />
        </svg>
      </div>
      <div className="leading-none">
        <div className="text-lg font-bold tracking-tight text-white">Bison</div>
        <div className="text-[9px] font-semibold uppercase tracking-[0.22em] text-teal-300/80">NSE · BSE Quant</div>
      </div>
    </Link>
  );
}

function Navbar() {
  const pathname = usePathname() || '/';
  const router = useRouter();
  const { token, user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener('scroll', onScroll);
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  const handleLogout = () => {
    logout();
    router.push('/login');
  };

  const initials = (user?.full_name || user?.email || '?')
    .split(/[\s@]/)
    .filter(Boolean)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase())
    .join('');

  return (
    <header className={cn('sticky top-0 z-50 transition-all duration-300', scrolled ? 'border-b border-white/[0.06] bg-ink-950/70 backdrop-blur-xl' : 'bg-transparent')}>
      <nav className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6">
        <Logo />

        {token && (
          <div className="hidden items-center gap-1 rounded-2xl border border-white/[0.08] bg-ink-900/50 p-1 backdrop-blur md:flex">
            {NAV.map((item) => {
              const active = item.match(pathname);
              const Icon = item.icon;
              return (
                <Link key={item.href} href={item.href} className={cn('relative flex items-center gap-2 rounded-xl px-3.5 py-2 text-sm font-medium transition-colors', active ? 'text-white' : 'text-slate-400 hover:text-white')}>
                  {active && (
                    <motion.span layoutId="nav-pill" className="absolute inset-0 rounded-xl bg-gradient-to-r from-brand-500/35 to-teal-500/20 ring-1 ring-white/10" transition={{ type: 'spring', stiffness: 380, damping: 30 }} />
                  )}
                  <Icon className="relative h-4 w-4" />
                  <span className="relative">{item.label}</span>
                </Link>
              );
            })}
          </div>
        )}

        <div className="flex items-center gap-2">
          {token ? (
            <>
              <div className="hidden items-center gap-2.5 rounded-xl border border-white/[0.08] bg-ink-900/50 py-1 pl-1 pr-3 sm:flex">
                <div className="grid h-7 w-7 place-items-center rounded-lg bg-gradient-to-br from-fuchsia-500 to-brand-500 text-[11px] font-bold text-white">{initials}</div>
                <span className="max-w-[140px] truncate text-xs text-slate-300">{user?.full_name || user?.email}</span>
              </div>
              <button onClick={handleLogout} className="hidden items-center gap-2 rounded-xl px-3 py-2 text-sm text-slate-400 transition hover:bg-rose-500/10 hover:text-rose-300 sm:flex" title="Sign out">
                <LogOut className="h-4 w-4" />
              </button>
              <button className="rounded-xl p-2 text-slate-300 hover:bg-white/10 md:hidden" onClick={() => setOpen((o) => !o)} aria-label="Menu">
                {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
              </button>
            </>
          ) : (
            <>
              <Link href="/login" className="rounded-xl px-4 py-2 text-sm font-medium text-slate-300 transition hover:text-white">
                Sign in
              </Link>
              <Link href="/register" className="flex items-center gap-1.5 rounded-xl bg-white px-4 py-2 text-sm font-semibold text-ink-950 transition hover:bg-slate-200">
                <Sparkles className="h-4 w-4" />
                Get started
              </Link>
            </>
          )}
        </div>
      </nav>

      <AnimatePresence>
        {open && token && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden border-t border-white/[0.06] bg-ink-950/95 backdrop-blur-xl md:hidden">
            <div className="space-y-1 p-3">
              {NAV.map((item) => {
                const Icon = item.icon;
                return (
                  <Link key={item.href} href={item.href} className={cn('flex items-center gap-3 rounded-xl px-4 py-3 text-sm', item.match(pathname) ? 'bg-white/10 text-white' : 'text-slate-400')}>
                    <Icon className="h-4 w-4" />
                    {item.label}
                  </Link>
                );
              })}
              <button onClick={handleLogout} className="flex w-full items-center gap-3 rounded-xl px-4 py-3 text-sm text-rose-300">
                <LogOut className="h-4 w-4" />
                Sign out
              </button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </header>
  );
}

function Footer() {
  return (
    <footer className="border-t border-white/[0.06] py-8">
      <div className="mx-auto flex max-w-7xl flex-col items-center justify-between gap-3 px-6 text-xs text-slate-500 sm:flex-row">
        <span>© {new Date().getFullYear()} Bison · Research & backtesting only. Not investment advice.</span>
        <span className="font-mono">zero look-ahead · next-bar-open fills · NSE statutory costs</span>
      </div>
    </footer>
  );
}

export default function Shell({ children }: { children: React.ReactNode }) {
  return (
    <AuthProvider>
      <ToastProvider>
        <AuroraBackground />
        <div className="flex min-h-screen flex-col">
          <Navbar />
          <main className="mx-auto w-full max-w-7xl flex-1 px-4 pb-20 pt-6 sm:px-6">{children}</main>
          <Footer />
        </div>
      </ToastProvider>
    </AuthProvider>
  );
}
