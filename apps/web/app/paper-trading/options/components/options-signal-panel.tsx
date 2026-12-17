'use client';

import { useState } from 'react';

import type { OptionsContract } from '@/types/options-paper-trading';

interface TrendScores {
  bullish: number;
  bearish: number;
  maximum: number;
}

interface TrendConditions {
  bullish: Record<string, boolean>;
  bearish: Record<string, boolean>;
}

interface OptionSignal {
  underlying_instrument_id: number;
  underlying_price: number;
  direction: string;
  option_type: 'CE' | 'PE';
  contract_id: number;
  contract_symbol: string;
  expiry: string;
  strike: number;
  lot_size: number;
  tick_size: number;
  entry_price: number;
  stop_loss: number;
  target: number;
  option_atr: number;
  risk_per_unit: number;
  reward_per_unit: number;
  risk_reward_ratio: number;
  lots: number;
  quantity: number;
  entry_value: number;
  entry_charges: number;
  estimated_exit_charges: number;
  required_capital: number;
  planned_loss: number;
  risk_budget: number;
  available_balance: number;
  remaining_balance: number;
  ml_probability: number;
  ml_threshold: number;
  option_candle_timestamp: string;
}

interface SignalResponse {
  status: 'signal_ready' | 'no_signal' | 'rejected';
  stage?: string;
  reason?: string;
  signal?: OptionSignal;
  probability?: number;
  threshold?: number;
  ml_probability?: number;
  trend_scores?: TrendScores;
  trend?: {
    direction: string;
    status: string;
    conditions?: TrendConditions;
    momentum_pct?: number;
    ema_spread_atr?: number;
    ema20?: number;
    ema50?: number;
    close?: number;
  };
}

interface OptionsSignalPanelProps {
  contract: OptionsContract | null;
}

function formatINR(value: number): string {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(value);
}

function formatPercent(value: number): string {
  return `${(value * 100).toFixed(2)}%`;
}

export function OptionsSignalPanel({ contract }: OptionsSignalPanelProps) {
  const [result, setResult] = useState<SignalResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function generateSignal() {
    if (!contract) return;

    setLoading(true);
    setError(null);
    setResult(null);

    try {
      const response = await fetch('/api/options/signals/generate', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          underlying_instrument_id: contract.underlying_instrument_id,
          ml_threshold: 0.55,
        }),
      });

      const data = (await response.json()) as SignalResponse & {
        error?: string;
      };

      if (!response.ok) {
        throw new Error(data.error || 'Unable to generate options signal.');
      }

      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to generate options signal.');
    } finally {
      setLoading(false);
    }
  }

  const signal = result?.signal;

  return (
    <section className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-gray-900">AI Options Signal</h2>
          <p className="mt-1 text-sm text-gray-500">
            Generate an advisory signal using the selected underlying.
          </p>
        </div>

        <button
          type="button"
          onClick={generateSignal}
          disabled={!contract || loading}
          className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {loading ? 'Generating...' : 'Generate Signal'}
        </button>
      </div>

      {!contract && (
        <p className="mt-4 text-sm text-gray-500">
          Select an options contract to generate a signal.
        </p>
      )}

      {error && <p className="mt-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}

      {result && !signal && (
        <div className="mt-4 rounded-lg bg-amber-50 p-4">
          <p className="font-medium text-amber-900">
            {result.status === 'no_signal' ? 'No signal' : 'Signal rejected'}
          </p>
          <p className="mt-1 text-sm text-amber-800">
            {result.reason || 'The signal could not be generated.'}
          </p>
          {result.stage && <p className="mt-2 text-xs text-amber-700">Stage: {result.stage}</p>}
          {result.trend_scores && (
            <div className="mt-3 grid grid-cols-2 gap-3">
              <div className="rounded-lg bg-white p-3">
                <p className="text-xs text-gray-500">Bullish score</p>
                <p className="text-lg font-semibold text-green-700">
                  {result.trend_scores.bullish}/{result.trend_scores.maximum}
                </p>
              </div>

              <div className="rounded-lg bg-white p-3">
                <p className="text-xs text-gray-500">Bearish score</p>
                <p className="text-lg font-semibold text-red-700">
                  {result.trend_scores.bearish}/{result.trend_scores.maximum}
                </p>
              </div>
            </div>
          )}

          {result.trend?.conditions && (
            <div className="mt-3 rounded-lg bg-white p-3">
              <p className="mb-2 text-sm font-semibold text-gray-900">Trend conditions</p>

              {Object.entries(result.trend.conditions.bullish).map(([condition, passed]) => (
                <div
                  key={`bullish-${condition}`}
                  className="flex justify-between gap-3 py-1 text-xs"
                >
                  <span className="text-gray-600">{condition.replaceAll('_', ' ')} (bullish)</span>
                  <span className={passed ? 'text-green-700' : 'text-red-700'}>
                    {passed ? 'Pass' : 'Fail'}
                  </span>
                </div>
              ))}

              {Object.entries(result.trend.conditions.bearish).map(([condition, passed]) => (
                <div
                  key={`bearish-${condition}`}
                  className="flex justify-between gap-3 py-1 text-xs"
                >
                  <span className="text-gray-600">{condition.replaceAll('_', ' ')} (bearish)</span>
                  <span className={passed ? 'text-green-700' : 'text-red-700'}>
                    {passed ? 'Pass' : 'Fail'}
                  </span>
                </div>
              ))}
            </div>
          )}

          {result.probability !== undefined && (
            <p className="mt-2 text-sm text-amber-800">
              ML probability: {formatPercent(result.probability)}
            </p>
          )}
          {result.ml_probability !== undefined && (
            <p className="mt-2 text-sm text-amber-800">
              ML probability: {formatPercent(result.ml_probability)}
            </p>
          )}
        </div>
      )}

      {signal && (
        <div className="mt-5 space-y-4">
          <div className="rounded-lg bg-green-50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="text-sm text-green-700">Approved signal</p>
                <p className="mt-1 text-xl font-bold text-green-900">BUY {signal.option_type}</p>
              </div>
              <div className="text-right">
                <p className="text-xs text-green-700">ML probability</p>
                <p className="text-xl font-semibold text-green-900">
                  {formatPercent(signal.ml_probability)}
                </p>
              </div>
            </div>
            <p className="mt-2 text-sm text-green-800">{signal.contract_symbol}</p>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-lg bg-gray-50 p-3">
              <p className="text-xs text-gray-500">Entry</p>
              <p className="mt-1 font-semibold text-gray-900">{formatINR(signal.entry_price)}</p>
            </div>
            <div className="rounded-lg bg-gray-50 p-3">
              <p className="text-xs text-gray-500">Stop-loss</p>
              <p className="mt-1 font-semibold text-red-700">{formatINR(signal.stop_loss)}</p>
            </div>
            <div className="rounded-lg bg-gray-50 p-3">
              <p className="text-xs text-gray-500">Target</p>
              <p className="mt-1 font-semibold text-green-700">{formatINR(signal.target)}</p>
            </div>
            <div className="rounded-lg bg-gray-50 p-3">
              <p className="text-xs text-gray-500">Risk / Reward</p>
              <p className="mt-1 font-semibold text-gray-900">
                1 : {signal.risk_reward_ratio.toFixed(2)}
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div>
              <p className="text-xs text-gray-500">Expiry</p>
              <p className="text-sm font-medium text-gray-900">{signal.expiry}</p>
            </div>
            <div>
              <p className="text-xs text-gray-500">Strike</p>
              <p className="text-sm font-medium text-gray-900">{signal.strike}</p>
            </div>
            <div>
              <p className="text-xs text-gray-500">Lots / Quantity</p>
              <p className="text-sm font-medium text-gray-900">
                {signal.lots} / {signal.quantity}
              </p>
            </div>
            <div>
              <p className="text-xs text-gray-500">ML threshold</p>
              <p className="text-sm font-medium text-gray-900">
                {formatPercent(signal.ml_threshold)}
              </p>
            </div>
          </div>

          <div className="rounded-lg border border-gray-200 p-4">
            <h3 className="text-sm font-semibold text-gray-900">Paper trade risk estimate</h3>
            <div className="mt-3 grid grid-cols-2 gap-3">
              <div>
                <p className="text-xs text-gray-500">Required capital</p>
                <p className="font-semibold text-gray-900">{formatINR(signal.required_capital)}</p>
              </div>
              <div>
                <p className="text-xs text-gray-500">Planned loss</p>
                <p className="font-semibold text-red-700">{formatINR(signal.planned_loss)}</p>
              </div>
              <div>
                <p className="text-xs text-gray-500">Risk budget</p>
                <p className="font-medium text-gray-900">{formatINR(signal.risk_budget)}</p>
              </div>
              <div>
                <p className="text-xs text-gray-500">Remaining balance</p>
                <p className="font-medium text-gray-900">{formatINR(signal.remaining_balance)}</p>
              </div>
            </div>
          </div>

          <p className="text-xs text-gray-500">
            This is an advisory signal only. It does not place a paper order. Review the contract
            and market quote before manually submitting an order.
          </p>
        </div>
      )}
    </section>
  );
}
