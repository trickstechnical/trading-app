'use client';

import type { PaperDashboard } from '@/lib/api/paper-trading';

interface AccountSummaryProps {
  account?: PaperDashboard['account'];
}

function formatCurrency(value: number) {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(value);
}

function SummaryCard({
  label,
  value,
  positive,
}: {
  label: string;
  value: string;
  positive?: boolean;
}) {
  return (
    <div className="rounded-xl bg-white p-5 shadow-lg">
      <p className="text-sm text-gray-500">{label}</p>

      <p
        className={`mt-2 text-2xl font-semibold ${
          positive === undefined ? 'text-gray-900' : positive ? 'text-green-600' : 'text-red-600'
        }`}
      >
        {value}
      </p>
    </div>
  );
}

export function AccountSummary({ account }: AccountSummaryProps) {
  return (
    <section className="space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <h2 className="text-lg font-semibold">Account Overview</h2>

        <p className="text-sm text-gray-500">
          Cash is shared between equity and options paper trading. Equity valuation and P&L are
          shown separately from options.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <SummaryCard
          label="Initial Capital"
          value={formatCurrency(account?.initial_balance ?? 0)}
        />

        <SummaryCard
          label="Shared Available Balance"
          value={formatCurrency(account?.available_balance ?? 0)}
        />

        <SummaryCard
          label="Equity Holdings Market Value"
          value={formatCurrency(account?.market_value ?? 0)}
        />

        <SummaryCard
          label="Shared Cash + Equity Holdings"
          value={formatCurrency(account?.equity ?? 0)}
        />

        <SummaryCard
          label="Equity Realized P&L"
          value={formatCurrency(account?.realized_pnl ?? 0)}
          positive={(account?.realized_pnl ?? 0) >= 0}
        />

        <SummaryCard
          label="Equity Unrealized P&L"
          value={formatCurrency(account?.unrealized_pnl ?? 0)}
          positive={(account?.unrealized_pnl ?? 0) >= 0}
        />
      </div>
    </section>
  );
}
