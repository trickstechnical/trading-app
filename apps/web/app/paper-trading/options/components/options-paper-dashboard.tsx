'use client';
import { useCallback, useState } from 'react';
import { useOptionsPaperDashboard } from '@/lib/api/options-paper-trading';
import {
  OptionsPaperOrder,
  OptionsPaperPosition,
  OptionsPaperTrade,
} from '@/types/options-paper-trading';
import { OptionsContractSelector } from './options-contract-selector';
import type { OptionsContract } from '@/types/options-paper-trading';
import { OptionsPaperOrderForm } from './options-paper-order-form';
import { OptionsSignalPanel } from './options-signal-panel';

function formatINR(value: string | number) {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(Number(value));
}

function formatDate(value: string | null) {
  if (!value) return '—';

  return new Date(value).toLocaleString('en-IN');
}

function SummaryCard({ title, value }: { title: string; value: string }) {
  return (
    <section className="rounded-xl border bg-white p-5 shadow-sm">
      <p className="text-sm text-gray-500">{title}</p>
      <p className="mt-2 text-2xl font-semibold">{value}</p>
    </section>
  );
}

function PositionsTable({ positions }: { positions: OptionsPaperPosition[] }) {
  return (
    <section className="rounded-xl border bg-white p-5">
      <h2 className="mb-4 text-lg font-semibold">Open Options Positions</h2>

      {positions.length === 0 ? (
        <p className="text-sm text-gray-500">No open options positions.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b text-gray-500">
              <tr>
                <th className="py-3 pr-4">Contract</th>
                <th className="py-3 pr-4">Quantity</th>
                <th className="py-3 pr-4">Average Price</th>
                <th className="py-3 pr-4">Stop Loss</th>
                <th className="py-3 pr-4">Target</th>
                <th className="py-3">Updated</th>
              </tr>
            </thead>

            <tbody>
              {positions.map((position) => (
                <tr key={position.id} className="border-b last:border-0">
                  <td className="py-3 pr-4 font-medium">{position.symbol}</td>
                  <td className="py-3 pr-4">{position.quantity}</td>
                  <td className="py-3 pr-4">{formatINR(position.average_price)}</td>
                  <td className="py-3 pr-4">
                    {position.stop_loss ? formatINR(position.stop_loss) : '—'}
                  </td>
                  <td className="py-3 pr-4">
                    {position.target_price ? formatINR(position.target_price) : '—'}
                  </td>
                  <td className="py-3">{formatDate(position.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function OrdersTable({ orders }: { orders: OptionsPaperOrder[] }) {
  return (
    <section className="rounded-xl border bg-white p-5">
      <h2 className="mb-4 text-lg font-semibold">Recent Orders</h2>

      {orders.length === 0 ? (
        <p className="text-sm text-gray-500">No options orders yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b text-gray-500">
              <tr>
                <th className="py-3 pr-4">Contract</th>
                <th className="py-3 pr-4">Side</th>
                <th className="py-3 pr-4">Quantity</th>
                <th className="py-3 pr-4">Price</th>
                <th className="py-3 pr-4">Charges</th>
                <th className="py-3 pr-4">Status</th>
                <th className="py-3">Date</th>
              </tr>
            </thead>

            <tbody>
              {orders.map((order) => (
                <tr key={order.id} className="border-b last:border-0">
                  <td className="py-3 pr-4 font-medium">{order.symbol}</td>
                  <td
                    className={`py-3 pr-4 font-medium ${
                      order.side === 'BUY' ? 'text-green-600' : 'text-red-600'
                    }`}
                  >
                    {order.side}
                  </td>
                  <td className="py-3 pr-4">{order.quantity}</td>
                  <td className="py-3 pr-4">{formatINR(order.price)}</td>
                  <td className="py-3 pr-4">{formatINR(order.charges)}</td>
                  <td className="py-3 pr-4">{order.status}</td>
                  <td className="py-3">{formatDate(order.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function TradesTable({ trades }: { trades: OptionsPaperTrade[] }) {
  return (
    <section className="rounded-xl border bg-white p-5">
      <h2 className="mb-4 text-lg font-semibold">Completed Trades</h2>

      {trades.length === 0 ? (
        <p className="text-sm text-gray-500">No completed options trades.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b text-gray-500">
              <tr>
                <th className="py-3 pr-4">Contract</th>
                <th className="py-3 pr-4">Quantity</th>
                <th className="py-3 pr-4">Entry</th>
                <th className="py-3 pr-4">Exit</th>
                <th className="py-3 pr-4">Net P&L</th>
                <th className="py-3 pr-4">Exit Reason</th>
                <th className="py-3">Date</th>
              </tr>
            </thead>

            <tbody>
              {trades.map((trade) => (
                <tr key={trade.id} className="border-b last:border-0">
                  <td className="py-3 pr-4 font-medium">{trade.symbol}</td>
                  <td className="py-3 pr-4">{trade.quantity}</td>
                  <td className="py-3 pr-4">{formatINR(trade.entry_price)}</td>
                  <td className="py-3 pr-4">{formatINR(trade.exit_price)}</td>
                  <td
                    className={`py-3 pr-4 font-medium ${
                      Number(trade.net_pnl) >= 0 ? 'text-green-600' : 'text-red-600'
                    }`}
                  >
                    {formatINR(trade.net_pnl)}
                  </td>
                  <td className="py-3 pr-4">{trade.exit_reason}</td>
                  <td className="py-3">{formatDate(trade.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function OptionsPaperDashboard() {
  const { data, isLoading, isFetching, isError, error, dataUpdatedAt, refetch } =
    useOptionsPaperDashboard();

  const [selectedContract, setSelectedContract] = useState<OptionsContract | null>(null);

  const handleContractSelected = useCallback((contract: OptionsContract | null) => {
    setSelectedContract(contract);
  }, []);

  const availableQuantity =
    data?.positions.find((position) => position.option_contract_id === selectedContract?.id)
      ?.quantity ?? 0;

  if (isLoading) {
    return <p className="p-6">Loading options paper-trading dashboard...</p>;
  }

  if (isError) {
    return <p className="p-6 text-red-500">{error.message}</p>;
  }

  if (!data) return null;

  return (
    <main className="space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Options Paper Trading</h1>
          <p className="mt-1 text-sm text-gray-500">
            Last updated:{' '}
            {dataUpdatedAt
              ? new Date(dataUpdatedAt).toLocaleTimeString('en-IN')
              : 'Not updated yet'}
          </p>
        </div>

        <div className="flex items-center gap-3">
          <span className="text-sm text-gray-500">
            {isFetching ? 'Refreshing...' : 'Up to date'}
          </span>

          <button
            type="button"
            onClick={() => refetch()}
            disabled={isFetching}
            className="rounded-md border px-4 py-2 text-sm disabled:opacity-50"
          >
            Refresh
          </button>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <SummaryCard title="Initial Capital" value={formatINR(data.account.initial_balance)} />
        <SummaryCard title="Shared Available Balance" value={formatINR(data.account.balance)} />
        <SummaryCard title="Used Capital" value={formatINR(data.account.used_capital)} />
        <SummaryCard title="Realized Options P&L" value={formatINR(data.total_realized_pnl)} />
      </div>

      <OptionsContractSelector onContractSelected={handleContractSelected} />
      <OptionsSignalPanel key={selectedContract?.id ?? 'no-contract'} contract={selectedContract} />

      <OptionsPaperOrderForm contract={selectedContract} availableQuantity={availableQuantity} />
      <PositionsTable positions={data.positions} />
      <OrdersTable orders={data.orders} />
      <TradesTable trades={data.trades} />
    </main>
  );
}
