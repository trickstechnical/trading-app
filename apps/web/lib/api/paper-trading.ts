import { useQuery } from '@tanstack/react-query';
import {
  PaperPosition,
  PaperTrade,
  PaperOrder,
  PerformanceStats,
  EquityPoint,
  PnlPoint,
} from '@/types/paper-trading';

export interface PaperDashboard {
  account: {
    initial_balance: number;
    available_balance: number;
    market_value: number;
    equity: number;
    realized_pnl: number;
    unrealized_pnl: number;
    total_pnl: number;
    return_percentage: number;
  };
  positions: PaperPosition[];
  recent_orders: PaperOrder[];
  recent_trades: PaperTrade[];
  performance: PerformanceStats;
  equity_curve: EquityPoint[];
  pnl_history: PnlPoint[];
  market?: {
    symbol: string;
    current_price: number;
  };
}

export interface LatestSignal {
  symbol: string;
  interval: string;
  signal: 'BUY' | 'SELL' | 'WAIT';
  buy_score: number;
  sell_score: number;
  entry_price: number | null;
  stop_loss: number | null;
  target_price: number | null;
  risk_reward_ratio: number | null;
  timestamp: string;
  created_at: string | null;
  volume_confirmed: boolean;
  breakdown: {
    price_action: { buy: number; sell: number; max: number };
    trend: { buy: number; sell: number; max: number };
    volume: { buy: number; sell: number; max: number };
    vwap: { buy: number; sell: number; max: number };
  };
  indicators: {
    ema20: number;
    ema50: number;
    vwap: number;
    atr14: number;
    average_volume_20: number;
  };
}

async function fetchPaperDashboard(): Promise<PaperDashboard> {
  const response = await fetch('/api/paper-trading/dashboard', {
    cache: 'no-store',
  });

  if (!response.ok) {
    throw new Error('Failed to fetch paper-trading dashboard.');
  }

  return response.json();
}

export function usePaperDashboard() {
  return useQuery({
    queryKey: ['paper-trading', 'dashboard'],
    queryFn: fetchPaperDashboard,
    staleTime: 5_000,
    refetchInterval: 10_000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
    retry: 1,
  });
}

async function fetchLatestSignal(): Promise<LatestSignal> {
  const response = await fetch('/api/signals/latest?symbol=NSE:SBIN-EQ', { cache: 'no-store' });

  if (!response.ok) {
    const result = await response.json();
    throw new Error(result.error || 'Failed to fetch latest signal.');
  }

  return response.json();
}

export function useLatestSignal() {
  return useQuery({
    queryKey: ['signals', 'latest', 'NSE:SBIN-EQ'],
    queryFn: fetchLatestSignal,
    staleTime: 5_000,
    refetchInterval: 10_000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
    retry: 1,
  });
}
