import { useQuery } from '@tanstack/react-query';

import {
  OptionsPaperAccount,
  OptionsPaperDashboard,
  OptionsPaperOrdersResponse,
  OptionsPaperPositionsResponse,
  OptionsPaperTradesResponse,
} from '@/types/options-paper-trading';

async function fetchOptionsResource<T>(resource: string): Promise<T> {
  const response = await fetch(`/api/options/paper/${resource}`, {
    cache: 'no-store',
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.error || `Failed to fetch options ${resource}.`);
  }

  return data;
}

async function fetchOptionsPaperDashboard(): Promise<OptionsPaperDashboard> {
  const [account, positions, orders, trades] = await Promise.all([
    fetchOptionsResource<OptionsPaperAccount>('account'),
    fetchOptionsResource<OptionsPaperPositionsResponse>('positions'),
    fetchOptionsResource<OptionsPaperOrdersResponse>('orders'),
    fetchOptionsResource<OptionsPaperTradesResponse>('trades'),
  ]);

  return {
    account,
    positions: positions.positions,
    orders: orders.orders,
    trades: trades.trades,
    total_realized_pnl: trades.total_realized_pnl,
  };
}

export function useOptionsPaperDashboard() {
  return useQuery({
    queryKey: ['options-paper-trading', 'dashboard'],
    queryFn: fetchOptionsPaperDashboard,
    staleTime: 5_000,
    refetchInterval: 10_000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
    retry: 1,
  });
}
