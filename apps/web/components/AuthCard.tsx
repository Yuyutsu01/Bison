'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { motion, AnimatePresence } from 'framer-motion';
import { ArrowRight, Lock, Mail, ShieldCheck, User, Zap, LineChart } from 'lucide-react';
import { useAuth } from '../lib/auth';
import { apiError } from '../lib/api';
import { Button } from './ui';

export default function AuthCard({ mode }: { mode: 'login' | 'register' }) {
  const router = useRouter();
  const params = useSearchParams();
  const next = params.get('next') || '/';
  const { login, register } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const isLogin = mode === 'login';

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    if (!isLogin && password.length < 8) {
      setError('Password must be at least 8 characters.');
      return;
    }
    setLoading(true);
    try {
      if (isLogin) await login(email, password);
      else await register(email, password, fullName);
      router.push(next.startsWith('/') ? next : '/');
    } catch (err) {
      setError(apiError(err, isLogin ? 'Login failed. Check your credentials.' : 'Registration failed.'));
      setLoading(false);
    }
  };

  return (
    <div className="grid min-h-[calc(100vh-12rem)] items-center gap-10 py-6 lg:grid-cols-2">
      <motion.div initial={{ opacity: 0, x: -24 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.6 }} className="hidden space-y-8 lg:block">
        <h1 className="text-5xl font-bold leading-[1.05] tracking-tight">
          <span className="text-gradient">Backtest like a quant desk.</span>
          <br />
          <span className="text-slate-300">Without writing code.</span>
        </h1>
        <p className="max-w-md text-slate-400">
          Visual rule builder, next-bar-open execution, and statutory Indian transaction costs, so the number you see is the number you would have banked.
        </p>
        <div className="space-y-3">
          {[
            { icon: ShieldCheck, text: 'Zero look-ahead bias, enforced by the engine' },
            { icon: Zap, text: 'Live progress & cancellable simulations' },
            { icon: LineChart, text: 'Trade-level inspector with indicator snapshots' },
          ].map(({ icon: Icon, text }, i) => (
            <motion.div key={text} initial={{ opacity: 0, x: -12 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.25 + i * 0.1 }} className="flex items-center gap-3 text-sm text-slate-300">
              <span className="grid h-8 w-8 place-items-center rounded-lg border border-white/10 bg-white/[0.04] text-teal-300">
                <Icon className="h-4 w-4" />
              </span>
              {text}
            </motion.div>
          ))}
        </div>
      </motion.div>

      <motion.div initial={{ opacity: 0, y: 24, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ duration: 0.55, ease: [0.22, 1, 0.36, 1] }} className="mx-auto w-full max-w-md">
        <div className="gradient-border glass rounded-3xl p-8">
          <div className="mb-7 text-center">
            <h2 className="text-2xl font-bold text-white">{isLogin ? 'Welcome back' : 'Create your account'}</h2>
            <p className="mt-1 text-sm text-slate-400">{isLogin ? 'Sign in to your trading workspace' : 'Start building strategies in under a minute'}</p>
          </div>

          <AnimatePresence>
            {error && (
              <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} className="mb-4 overflow-hidden rounded-xl border border-rose-400/25 bg-rose-500/10 px-4 py-3 text-sm text-rose-200" role="alert">
                {error}
              </motion.div>
            )}
          </AnimatePresence>

          <form onSubmit={submit} className="space-y-4">
            {!isLogin && (
              <IconInput icon={<User className="h-4 w-4" />} label="Full name" value={fullName} onChange={setFullName} placeholder="Aarav Sharma" autoComplete="name" required />
            )}
            <IconInput icon={<Mail className="h-4 w-4" />} label="Email" type="email" value={email} onChange={setEmail} placeholder="trader@example.com" autoComplete="email" required />
            <IconInput
              icon={<Lock className="h-4 w-4" />}
              label="Password"
              type="password"
              value={password}
              onChange={setPassword}
              placeholder={isLogin ? '••••••••' : 'At least 8 characters'}
              autoComplete={isLogin ? 'current-password' : 'new-password'}
              required
            />
            <Button type="submit" loading={loading} className="w-full" size="lg">
              {isLogin ? 'Sign in' : 'Create account'}
              {!loading && <ArrowRight className="h-4 w-4" />}
            </Button>
          </form>

          <p className="mt-6 text-center text-sm text-slate-400">
            {isLogin ? "Don't have an account? " : 'Already have an account? '}
            <Link href={`${isLogin ? '/register' : '/login'}${next !== '/' ? `?next=${encodeURIComponent(next)}` : ''}`} className="font-semibold text-brand-300 hover:text-brand-200">
              {isLogin ? 'Create one' : 'Sign in'}
            </Link>
          </p>
        </div>
      </motion.div>
    </div>
  );
}

function IconInput({
  icon,
  label,
  value,
  onChange,
  ...rest
}: { icon: React.ReactNode; label: string; value: string; onChange: (v: string) => void } & Omit<React.InputHTMLAttributes<HTMLInputElement>, 'onChange' | 'value'>) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      <div className="group relative mt-1.5">
        <span className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-500 transition group-focus-within:text-brand-300">{icon}</span>
        <input className="input pl-10" value={value} onChange={(e) => onChange(e.target.value)} {...rest} />
      </div>
    </label>
  );
}
