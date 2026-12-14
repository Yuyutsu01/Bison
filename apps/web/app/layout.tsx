import type { Metadata, Viewport } from 'next';
import '@fontsource-variable/inter';
import '@fontsource-variable/jetbrains-mono';
import './globals.css';
import Shell from '../components/Shell';

export const metadata: Metadata = {
  title: 'Bison · Algorithmic Trading Platform for NSE / BSE',
  description: 'Event-driven, zero look-ahead quantitative strategy builder and backtesting engine for Indian markets.',
};

export const viewport: Viewport = {
  themeColor: '#05070d',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen font-sans">
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
