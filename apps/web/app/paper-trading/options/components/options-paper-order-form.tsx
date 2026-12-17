'use client';

import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import type { OptionsContract } from '@/types/options-paper-trading';

type OrderSide = 'BUY' | 'SELL';

type Props = {
  contract: OptionsContract | null;
  availableQuantity: number;
};

type OptionMarketSnapshot = {
  option_contract_id: number;
  symbol: string;
  lot_size: number;
  tick_size: string;
  timestamp: string | null;
  ltp: string | null;
  bid_price: string | null;
  ask_price: string | null;
  bid_size: number | null;
  ask_size: number | null;
  volume_traded_today: number | null;
  open_interest: number | null;
  implied_volatility: string | null;
};

const SNAPSHOT_MAX_AGE_MS = 60_000;

async function fetchMarketSnapshot(
  contractId: number,
  signal?: AbortSignal,
): Promise<OptionMarketSnapshot> {
  const response = await fetch(`/api/options/market-snapshot?option_contract_id=${contractId}`, {
    cache: 'no-store',
    signal,
  });

  const result = (await response.json()) as OptionMarketSnapshot & {
    error?: string;
  };

  if (!response.ok) {
    throw new Error(result.error || 'Unable to fetch market snapshot.');
  }

  return result;
}

function isValidTickPrice(price: number, tickSize: number): boolean {
  if (!Number.isFinite(price) || !Number.isFinite(tickSize) || tickSize <= 0) {
    return false;
  }

  const steps = price / tickSize;
  return Math.abs(steps - Math.round(steps)) < 0.000001;
}

export function OptionsPaperOrderForm({ contract, availableQuantity }: Props) {
  const queryClient = useQueryClient();

  const [side, setSide] = useState<OrderSide>('BUY');
  const [lots, setLots] = useState('1');
  const [quantity, setQuantity] = useState('');
  const [price, setPrice] = useState('');
  const [stopLoss, setStopLoss] = useState('');
  const [targetPrice, setTargetPrice] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState('');

  const [snapshot, setSnapshot] = useState<OptionMarketSnapshot | null>(null);
  const [snapshotLoading, setSnapshotLoading] = useState(false);
  const [snapshotError, setSnapshotError] = useState('');
  const [currentTime, setCurrentTime] = useState(Date.now());

  const snapshotTimestamp = snapshot?.timestamp ? new Date(snapshot.timestamp).getTime() : NaN;

  const snapshotAge = currentTime - snapshotTimestamp;

  const snapshotFresh =
    Number.isFinite(snapshotTimestamp) && snapshotAge >= 0 && snapshotAge <= SNAPSHOT_MAX_AGE_MS;

  const snapshotAgeSeconds = Number.isFinite(snapshotAge)
    ? Math.max(0, Math.floor(snapshotAge / 1000))
    : null;

  useEffect(() => {
    const interval = window.setInterval(() => {
      setCurrentTime(Date.now());
    }, 5000);

    return () => window.clearInterval(interval);
  }, []);

  // Load a fresh snapshot whenever the selected contract changes.
  useEffect(() => {
    if (!contract) {
      setSnapshot(null);
      setSnapshotError('');
      setPrice('');
      return;
    }

    const controller = new AbortController();

    setSnapshot(null);
    setSnapshotError('');
    setSnapshotLoading(true);
    setPrice('');
    setSide('BUY');
    setMessage('');

    async function loadSnapshot() {
      try {
        const result = await fetchMarketSnapshot(contract!.id, controller.signal);

        setSnapshot(result);
        setCurrentTime(Date.now());

        if (result.ask_price) {
          setPrice(result.ask_price);
        } else if (result.ltp) {
          setPrice(result.ltp);
        }
      } catch (err) {
        if (controller.signal.aborted) return;

        setSnapshot(null);
        setSnapshotError(err instanceof Error ? err.message : 'Unable to fetch market snapshot.');
      } finally {
        if (!controller.signal.aborted) {
          setSnapshotLoading(false);
        }
      }
    }

    void loadSnapshot();

    return () => controller.abort();
  }, [contract?.id]);

  async function refreshSnapshot() {
    if (!contract) return;

    try {
      setSnapshotLoading(true);
      setSnapshotError('');
      setMessage('');

      const result = await fetchMarketSnapshot(contract.id);

      setSnapshot(result);
      setCurrentTime(Date.now());

      const referencePrice =
        side === 'BUY' ? result.ask_price || result.ltp : result.bid_price || result.ltp;

      if (referencePrice) {
        setPrice(referencePrice);
      }
    } catch (err) {
      setSnapshot(null);
      setSnapshotError(err instanceof Error ? err.message : 'Unable to refresh market snapshot.');
    } finally {
      setSnapshotLoading(false);
    }
  }

  function resetForm() {
    setLots('1');
    setQuantity('');
    setPrice('');
    setStopLoss('');
    setTargetPrice('');
  }

  async function submitOrder() {
    if (!contract) return;

    setMessage('');

    if (!snapshot || !snapshotFresh) {
      setMessage('Market snapshot is missing or stale. Refresh it before placing an order.');
      return;
    }

    if (!contract.tradable) {
      setMessage('This contract is not tradable.');
      return;
    }

    const orderPrice = Number(price);
    const tickSize = Number(contract.tick_size);

    if (!Number.isFinite(orderPrice) || orderPrice <= 0) {
      setMessage('Enter a valid order price.');
      return;
    }

    if (!isValidTickPrice(orderPrice, tickSize)) {
      setMessage(`Price must follow the contract tick size of ₹${tickSize}.`);
      return;
    }

    if (side === 'BUY') {
      const lotCount = Number(lots);

      if (!Number.isInteger(lotCount) || lotCount <= 0) {
        setMessage('Enter a valid number of lots.');
        return;
      }

      const stop = stopLoss === '' ? null : Number(stopLoss);
      const target = targetPrice === '' ? null : Number(targetPrice);

      if (stop !== null && (!Number.isFinite(stop) || stop <= 0)) {
        setMessage('Enter a valid stop-loss price.');
        return;
      }

      if (target !== null && (!Number.isFinite(target) || target <= 0)) {
        setMessage('Enter a valid target price.');
        return;
      }

      if (stop !== null && !isValidTickPrice(stop, tickSize)) {
        setMessage(`Stop loss must follow the tick size of ₹${tickSize}.`);
        return;
      }

      if (target !== null && !isValidTickPrice(target, tickSize)) {
        setMessage(`Target must follow the tick size of ₹${tickSize}.`);
        return;
      }

      if (stop !== null && stop >= orderPrice) {
        setMessage('Stop loss must be below the BUY price.');
        return;
      }

      if (target !== null && target <= orderPrice) {
        setMessage('Target must be above the BUY price.');
        return;
      }
    } else {
      const sellQuantity = Number(quantity);

      if (!Number.isInteger(sellQuantity) || sellQuantity <= 0) {
        setMessage('Enter a valid SELL quantity.');
        return;
      }

      if (sellQuantity > availableQuantity) {
        setMessage(`Maximum available quantity is ${availableQuantity}.`);
        return;
      }

      if (sellQuantity % contract.lot_size !== 0) {
        setMessage(`SELL quantity must be a multiple of ${contract.lot_size}.`);
        return;
      }
    }

    const confirmed = window.confirm(
      `${side} ${contract.symbol} at ₹${orderPrice.toFixed(2)}? This is a paper trade only.`,
    );

    if (!confirmed) return;

    try {
      setSubmitting(true);

      // Check snapshot freshness again immediately before submitting.
      const latestSnapshotAge = Date.now() - snapshotTimestamp;

      if (
        !Number.isFinite(latestSnapshotAge) ||
        latestSnapshotAge < 0 ||
        latestSnapshotAge > SNAPSHOT_MAX_AGE_MS
      ) {
        throw new Error('Market snapshot expired. Refresh it before placing an order.');
      }

      const endpoint = side === 'BUY' ? '/api/options/paper/buy' : '/api/options/paper/sell';

      const body =
        side === 'BUY'
          ? {
              option_contract_id: contract.id,
              lots: Number(lots),
              price: orderPrice,
              stop_loss: stopLoss === '' ? null : Number(stopLoss),
              target_price: targetPrice === '' ? null : Number(targetPrice),
            }
          : {
              option_contract_id: contract.id,
              quantity: Number(quantity),
              price: orderPrice,
              exit_reason: 'MANUAL',
            };

      const response = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });

      const result = (await response.json()) as {
        error?: string;
        message?: string;
      };

      if (!response.ok) {
        throw new Error(result.error || result.message || 'Order execution failed.');
      }

      setMessage(`${side} paper order executed successfully.`);

      await queryClient.invalidateQueries({
        queryKey: ['options-paper-trading', 'dashboard'],
      });

      resetForm();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Unable to execute paper order.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="space-y-5 rounded-xl border bg-white p-5 shadow-sm">
      <div>
        <h2 className="text-lg font-semibold">Manual Paper Order</h2>
        <p className="mt-1 text-sm text-gray-500">
          Orders are simulated. No live broker orders will be placed.
        </p>
      </div>

      {!contract ? (
        <p className="text-sm text-gray-500">Select a contract above to place a paper order.</p>
      ) : (
        <>
          <div className="rounded-lg bg-gray-50 p-3">
            <p className="font-semibold">{contract.symbol}</p>
            <p className="mt-1 text-xs text-gray-500">Contract ID: {contract.id}</p>
            <p className="mt-1 text-xs text-gray-500">
              Lot size: {contract.lot_size} · Tick size: {contract.tick_size}
            </p>
          </div>

          {/* Live option market snapshot */}
          <div className="space-y-3 rounded-lg border p-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold">Market Snapshot</h3>

              <button
                type="button"
                onClick={refreshSnapshot}
                disabled={snapshotLoading}
                className="rounded-md border px-3 py-1.5 text-xs font-medium disabled:opacity-50"
              >
                {snapshotLoading ? 'Refreshing...' : 'Refresh'}
              </button>
            </div>

            {snapshotLoading && !snapshot && (
              <p className="text-sm text-gray-500">Loading market prices...</p>
            )}

            {snapshotError && <p className="text-sm text-red-600">{snapshotError}</p>}

            {snapshot && (
              <>
                <div className="grid grid-cols-3 gap-3">
                  <div>
                    <p className="text-xs text-gray-500">LTP</p>
                    <p className="text-lg font-semibold">₹{snapshot.ltp ?? '—'}</p>
                  </div>

                  <div>
                    <p className="text-xs text-gray-500">Bid</p>
                    <p className="text-lg font-semibold text-red-600">
                      ₹{snapshot.bid_price ?? '—'}
                    </p>
                    <p className="text-xs text-gray-500">Size: {snapshot.bid_size ?? '—'}</p>
                  </div>

                  <div>
                    <p className="text-xs text-gray-500">Ask</p>
                    <p className="text-lg font-semibold text-green-600">
                      ₹{snapshot.ask_price ?? '—'}
                    </p>
                    <p className="text-xs text-gray-500">Size: {snapshot.ask_size ?? '—'}</p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-gray-500">
                  <span>
                    Snapshot:{' '}
                    {snapshot.timestamp
                      ? new Date(snapshot.timestamp).toLocaleString('en-IN', {
                          timeZone: 'Asia/Kolkata',
                        })
                      : 'Unknown'}
                  </span>

                  <span>
                    {snapshotAgeSeconds !== null ? `${snapshotAgeSeconds}s old` : 'Unknown age'}
                  </span>
                </div>

                {snapshotFresh ? (
                  <p className="text-xs font-medium text-green-700">Snapshot is fresh.</p>
                ) : (
                  <p className="text-xs font-medium text-red-600">
                    Snapshot is stale. Refresh before placing an order.
                  </p>
                )}
              </>
            )}
          </div>

          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => {
                setSide('BUY');
                setMessage('');

                const referencePrice = snapshot?.ask_price || snapshot?.ltp;
                if (referencePrice) setPrice(referencePrice);
              }}
              className={`rounded-md px-5 py-2 text-sm font-medium ${
                side === 'BUY' ? 'bg-green-600 text-white' : 'border text-gray-700'
              }`}
            >
              BUY
            </button>

            <button
              type="button"
              onClick={() => {
                setSide('SELL');
                setMessage('');

                const referencePrice = snapshot?.bid_price || snapshot?.ltp;
                if (referencePrice) setPrice(referencePrice);
              }}
              className={`rounded-md px-5 py-2 text-sm font-medium ${
                side === 'SELL' ? 'bg-red-600 text-white' : 'border text-gray-700'
              }`}
            >
              SELL
            </button>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {side === 'BUY' ? (
              <div>
                <label className="mb-1 block text-sm font-medium">Lots</label>
                <input
                  type="number"
                  min="1"
                  step="1"
                  value={lots}
                  onChange={(event) => setLots(event.target.value)}
                  className="w-full rounded-md border p-2"
                />
                <p className="mt-1 text-xs text-gray-500">
                  Quantity: {Number(lots) > 0 ? Number(lots) * contract.lot_size : 0}
                </p>
              </div>
            ) : (
              <div>
                <label className="mb-1 block text-sm font-medium">SELL Quantity</label>
                <input
                  type="number"
                  min={contract.lot_size}
                  step={contract.lot_size}
                  max={availableQuantity}
                  value={quantity}
                  onChange={(event) => setQuantity(event.target.value)}
                  className="w-full rounded-md border p-2"
                />
                <p className="mt-1 text-xs text-gray-500">Available: {availableQuantity}</p>
              </div>
            )}

            <div>
              <label className="mb-1 block text-sm font-medium">Price (₹)</label>
              <input
                type="number"
                min="0"
                step={contract.tick_size}
                value={price}
                onChange={(event) => setPrice(event.target.value)}
                className="w-full rounded-md border p-2"
                placeholder="Prefilled from market snapshot"
              />
              <p className="mt-1 text-xs text-gray-500">
                {side === 'BUY' ? 'Prefilled using ask price.' : 'Prefilled using bid price.'}
              </p>
            </div>

            {side === 'BUY' && (
              <>
                <div>
                  <label className="mb-1 block text-sm font-medium">Stop Loss (₹)</label>
                  <input
                    type="number"
                    min="0"
                    step={contract.tick_size}
                    value={stopLoss}
                    onChange={(event) => setStopLoss(event.target.value)}
                    className="w-full rounded-md border p-2"
                    placeholder="Optional"
                  />
                </div>

                <div>
                  <label className="mb-1 block text-sm font-medium">Target (₹)</label>
                  <input
                    type="number"
                    min="0"
                    step={contract.tick_size}
                    value={targetPrice}
                    onChange={(event) => setTargetPrice(event.target.value)}
                    className="w-full rounded-md border p-2"
                    placeholder="Optional"
                  />
                </div>
              </>
            )}
          </div>

          {side === 'SELL' && availableQuantity === 0 && (
            <p className="text-sm text-amber-700">
              You do not have an open position in this contract.
            </p>
          )}

          {message && (
            <p
              className={`text-sm ${
                message.includes('successfully') ? 'text-green-600' : 'text-red-600'
              }`}
            >
              {message}
            </p>
          )}

          <button
            type="button"
            onClick={submitOrder}
            disabled={
              submitting ||
              !contract.tradable ||
              !snapshotFresh ||
              snapshotLoading ||
              (side === 'SELL' && availableQuantity === 0)
            }
            className={`rounded-md px-5 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50 ${
              side === 'BUY' ? 'bg-green-600' : 'bg-red-600'
            }`}
          >
            {submitting ? 'Executing...' : `Execute Paper ${side}`}
          </button>
        </>
      )}
    </section>
  );
}
