import axios, { AxiosError } from 'axios';
import { instrumentQuery } from './instrumentSearch';

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';
export const TOKEN_KEY = 'bison_token';

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: { 'Content-Type': 'application/json' },
});

apiClient.interceptors.request.use((config) => {
  if (typeof window !== 'undefined') {
    const token = localStorage.getItem(TOKEN_KEY);
    if (token) config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (res) => res,
  (error: AxiosError) => {
    if (error.response?.status === 401 && typeof window !== 'undefined') {
      const hadToken = !!localStorage.getItem(TOKEN_KEY);
      localStorage.removeItem(TOKEN_KEY);
      window.dispatchEvent(new Event('bison:auth-changed'));
      const path = window.location.pathname;
      if (hadToken && !['/login', '/register', '/'].includes(path)) {
        window.location.href = `/login?next=${encodeURIComponent(path + window.location.search)}`;
      }
    }
    return Promise.reject(error);
  }
);

/** Normalises FastAPI error payloads (string | {errors} | validation array) into readable messages. */
export function apiErrors(err: unknown, fallback = 'Something went wrong.'): string[] {
  const e = err as AxiosError<any>;
  if (!e?.response) {
    return [e?.message === 'Network Error' ? 'Cannot reach the Bison API. Is the backend running on port 8000?' : fallback];
  }
  const detail = e.response.data?.detail;
  if (!detail) return [fallback];
  if (typeof detail === 'string') return [detail];
  if (Array.isArray(detail)) {
    return detail.map((d: any) => {
      const loc = Array.isArray(d.loc) ? d.loc.filter((x: any) => x !== 'body').join(' › ') : '';
      return loc ? `${loc}: ${d.msg}` : d.msg || String(d);
    });
  }
  if (Array.isArray(detail.errors)) return detail.errors.map(String);
  if (detail.message) return [String(detail.message)];
  return [fallback];
}

export const apiError = (err: unknown, fallback?: string) => apiErrors(err, fallback)[0];

// ---------------------------------------------------------------- Types

export interface Instrument {
  symbol: string;
  name: string;
  exchange: string;
  lot_size: number;
  tick_size: number;
  timeframes: string[];
  segment?: string;
  expiry?: string | null;
  strike?: number | null;
  option_type?: string | null;
}

export interface Coverage {
  timeframe: string;
  source: string;
  is_adjusted: boolean;
  first_ts: string;
  last_ts: string;
  row_count: number;
}

export interface DataProvenanceDTO {
  data_source: string;
  is_adjusted: boolean;
  adjustment_applied: boolean;
  range_start: string;
  range_end: string;
  missing_candles: number;
  expected_bars: number;
}

export interface Candle {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
}

export type OperandType = 'price' | 'indicator' | 'constant';

export interface Operand {
  type: OperandType;
  field?: string;
  name?: string;
  parameters?: Record<string, number | string>;
  value?: number;
}

export interface Condition {
  left: Operand;
  operator: string;
  right: Operand;
}

export interface RuleGroup {
  operator: 'AND' | 'OR' | 'NOT';
  conditions: Condition[];
}

export interface StrategyDSL {
  name: string;
  description?: string | null;
  version?: number;
  instrument: { symbol: string; exchange: string; timeframe: string };
  entry: RuleGroup;
  exit: RuleGroup;
  risk: {
    stop_loss_percent?: number | null;
    target_percent?: number | null;
    trailing_stop_percent?: number | null;
    max_holding_bars?: number | null;
    end_of_day_exit: boolean;
  };
  position_sizing: { type: string; value: number };
}

export interface StrategySummary {
  id: string;
  name: string;
  description?: string | null;
  current_version: number;
  created_at: string;
  symbol?: string | null;
  timeframe?: string | null;
  entry_rule_count?: number;
  exit_rule_count?: number;
}

export interface StrategyDetail {
  id: string;
  name: string;
  description?: string | null;
  current_version: number;
  dsl: StrategyDSL;
}

export interface TradeDTO {
  id: string;
  trade_identifier: string;
  symbol: string;
  side: string;
  entry_time: string;
  entry_price: number;
  exit_time?: string;
  exit_price?: number;
  quantity: number;
  gross_pnl: number;
  net_pnl: number;
  total_costs: number;
  exit_reason?: string;
  entry_indicators?: Record<string, number>;
  exit_indicators?: Record<string, number>;
}

export interface PortfolioDTO {
  id: string;
  initial_capital: number;
  cash: number;
  equity: number;
  realized_pnl: number;
  unrealized_pnl: number;
  total_pnl: number;
  gross_exposure: number;
  net_exposure: number;
}

export interface PositionDTO {
  id: string;
  symbol: string;
  side: string;
  quantity: number;
  average_entry_price: number;
  current_price: number;
  realized_pnl: number;
  unrealized_pnl: number;
  status: string;
  opened_at: string;
  last_updated_at: string;
  holding_bars: number;
}

export interface RiskEventDTO {
  id: string;
  position_id?: string;
  symbol: string;
  event_type: string;
  timestamp: string;
  trigger_price: number;
  reason: string;
}

export interface OrderDTO {
  id: string;
  signal_id: string;
  instrument_id: string;
  symbol: string;
  side: string;
  order_type: string;
  quantity: number;
  status: string;
  execution_policy: string;
  created_at: string;
  eligible_at: string;
  idempotency_key: string;
  rejection_reason?: string;
}

export interface ExecutionDTO {
  id: string;
  order_id: string;
  instrument_id: string;
  symbol: string;
  timestamp: string;
  side: string;
  quantity: number;
  reference_price: number;
  execution_price: number;
  slippage: number;
  status: string;
}

export interface EquityPointDTO {
  timestamp: string;
  equity: number;
  cash: number;
  drawdown: number;
  drawdown_percent: number;
}

export interface CostProfileVersionDTO {
  id: string;
  version: number;
  name: string;
  effective_from: string;
  effective_to: string;
  asset_class: string;
  brokerage_model: string;
  brokerage_rate: number;
  brokerage_cap: number;
  brokerage_flat: number;
  stt_buy_rate: number;
  stt_sell_rate: number;
  exchange_charge_rate: number;
  sebi_fee_rate: number;
  stamp_duty_rate: number;
  gst_rate: number;
}

export interface CostProfileDTO {
  id: string;
  name: string;
  description?: string;
  asset_class: string;
  versions: CostProfileVersionDTO[];
}

export interface TransactionCostBreakdownDTO {
  id: string;
  execution_id: string;
  turnover: number;
  brokerage: number;
  stt: number;
  exchange_charges: number;
  sebi_fees: number;
  stamp_duty: number;
  gst: number;
  other_charges: number;
  total_cost: number;
}

export interface BacktestStatusDTO {
  id: string;
  status: string;
  progress: number;
  processed_bars: number;
  total_bars: number;
  started_at?: string;
  completed_at?: string;
  error_code?: string;
  error_message?: string;
}

export interface BacktestSummaryDTO {
  id: string;
  strategy_id: string;
  strategy_name: string;
  status: string;
  progress: number;
  run_identity?: string;
  engine_version?: string;
  error_code?: string;
  error_message?: string;
  initial_capital: number;
  final_capital?: number;
  total_net_pnl?: number;
  total_trades: number;
  win_rate?: number;
  profit_factor?: number;
  sharpe_ratio?: number;
  max_drawdown_percent?: number;
  symbol?: string;
  timeframe?: string;
  slippage_type?: string;
  slippage_value?: number;
  cost_profile_version_id?: string;
  total_transaction_costs?: number;
  created_at: string;
  started_at?: string;
  completed_at?: string;
}

export interface BacktestDetailDTO extends BacktestSummaryDTO {
  equity_curve?: EquityPointDTO[];
  execution_metrics?: Record<string, any>;
  trades: TradeDTO[];
  portfolio?: PortfolioDTO;
  data?: DataProvenanceDTO | null;
}

export interface RunBacktestRequest {
  strategy_id: string;
  version?: number;
  initial_capital: number;
  slippage_type: 'ZERO' | 'FIXED_POINTS' | 'PERCENTAGE';
  slippage_value: number;
  cost_profile_version_id?: string | null;
  start_date?: string;
  end_date?: string;
  price_adjustment?: 'adjusted' | 'raw';
}

export const TERMINAL_STATUSES = ['COMPLETED', 'FAILED', 'CANCELLED'];
export const isActiveStatus = (s: string) => ['QUEUED', 'RUNNING', 'CANCELLING', 'CREATED'].includes(s);

// ---------------------------------------------------------------- Endpoints

export const api = {
  /** `segment` may be a list (sent comma-separated, e.g. "EQ,INDEX"). */
  instruments: (params?: { q?: string; segment?: string | readonly string[]; limit?: number }) =>
    apiClient
      .get<Instrument[]>('/instruments', { params: params ? instrumentQuery(params) : undefined })
      .then((r) => r.data),
  coverage: (symbol: string) =>
    apiClient.get<Coverage[]>(`/instruments/${encodeURIComponent(symbol)}/coverage`).then((r) => r.data),
  candles: (symbol: string, timeframe = '5m', limit = 5000) =>
    apiClient.get<Candle[]>(`/instruments/${symbol}/candles`, { params: { timeframe, limit } }).then((r) => r.data),

  strategies: () => apiClient.get<StrategySummary[]>('/strategies').then((r) => r.data),
  strategy: (id: string) => apiClient.get<StrategyDetail>(`/strategies/${id}`).then((r) => r.data),
  createStrategy: (dsl: StrategyDSL) => apiClient.post<StrategySummary>('/strategies', dsl).then((r) => r.data),
  newVersion: (id: string, dsl: StrategyDSL) =>
    apiClient.post<StrategyDetail>(`/strategies/${id}/versions`, dsl).then((r) => r.data),
  validateStrategy: (dsl: StrategyDSL) =>
    apiClient.post<{ is_valid: boolean; errors: string[] }>('/strategies/validate', dsl).then((r) => r.data),
  deleteStrategy: (id: string) => apiClient.delete(`/strategies/${id}`),

  backtests: (params?: { status?: string; strategy_id?: string; limit?: number }) =>
    apiClient.get<BacktestSummaryDTO[]>('/backtests', { params }).then((r) => r.data),
  backtest: (id: string) => apiClient.get<BacktestDetailDTO>(`/backtests/${id}`).then((r) => r.data),
  backtestStatus: (id: string) => apiClient.get<BacktestStatusDTO>(`/backtests/${id}/status`).then((r) => r.data),
  runBacktest: (req: RunBacktestRequest) => apiClient.post<BacktestSummaryDTO>('/backtests', req).then((r) => r.data),
  cancelBacktest: (id: string) => apiClient.post<BacktestStatusDTO>(`/backtests/${id}/cancel`).then((r) => r.data),
  deleteBacktest: (id: string) => apiClient.delete(`/backtests/${id}`),
  backtestCosts: (id: string) =>
    apiClient.get<TransactionCostBreakdownDTO[]>(`/backtests/${id}/costs`).then((r) => r.data),
  backtestOrders: (id: string) => apiClient.get<OrderDTO[]>(`/backtests/${id}/orders`).then((r) => r.data),
  backtestExecutions: (id: string) =>
    apiClient.get<ExecutionDTO[]>(`/backtests/${id}/executions`).then((r) => r.data),
  backtestRiskEvents: (id: string) =>
    apiClient.get<RiskEventDTO[]>(`/backtests/${id}/risk-events`).then((r) => r.data),
  backtestPositions: (id: string) =>
    apiClient.get<PositionDTO[]>(`/backtests/${id}/positions`).then((r) => r.data),

  /** CSV export needs the bearer token, so it is fetched as a blob rather than opened in a new tab. */
  downloadTradesCsv: async (id: string) => {
    const res = await apiClient.get(`/backtests/${id}/export/csv`, { responseType: 'blob' });
    const url = URL.createObjectURL(res.data);
    const a = document.createElement('a');
    a.href = url;
    a.download = `bison_trades_${id.slice(0, 8)}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  costProfiles: () => apiClient.get<CostProfileDTO[]>('/cost-profiles').then((r) => r.data),
};

// Back-compat named helpers
export const getCostProfiles = api.costProfiles;
export const getBacktestCosts = api.backtestCosts;
export const getBacktestStatus = api.backtestStatus;
export const cancelBacktest = api.cancelBacktest;
