'use client';

import { useEffect, useState } from 'react';

interface Underlying {
  id: number;
  symbol: string;
  name: string;
  exchange: string;
}

export interface OptionContract {
  id: number;
  symbol: string;
  underlying_instrument_id: number;
  exchange: string;
  expiry_date: string;
  strike_price: number;
  option_type: 'CE' | 'PE';
  lot_size: number;
  tick_size: number;
  tradable: boolean;
}

interface UnderlyingsResponse {
  count: number;
  underlyings: Underlying[];
}

interface ExpiriesResponse {
  count: number;
  expiries: string[];
}

interface ContractsResponse {
  count: number;
  contracts: OptionContract[];
}

async function fetchOptionsData<T>(url: string): Promise<T> {
  const response = await fetch(url, { cache: 'no-store' });

  if (!response.ok) {
    throw new Error(`Request failed (${response.status})`);
  }

  return response.json() as Promise<T>;
}

export function OptionsContractSelector({
  onContractSelected,
}: {
  onContractSelected: (contract: OptionContract | null) => void;
}) {
  const [underlyings, setUnderlyings] = useState<Underlying[]>([]);
  const [expiries, setExpiries] = useState<string[]>([]);
  const [contracts, setContracts] = useState<OptionContract[]>([]);

  const [underlyingSymbol, setUnderlyingSymbol] = useState('');
  const [expiry, setExpiry] = useState('');
  const [optionType, setOptionType] = useState<'CE' | 'PE'>('CE');
  const [contractId, setContractId] = useState('');

  const [loadingUnderlyings, setLoadingUnderlyings] = useState(true);
  const [loadingExpiries, setLoadingExpiries] = useState(false);
  const [loadingContracts, setLoadingContracts] = useState(false);
  const [error, setError] = useState('');

  // Load underlyings.
  useEffect(() => {
    const controller = new AbortController();

    async function loadUnderlyings() {
      try {
        setLoadingUnderlyings(true);
        const response = await fetch('/api/options/underlyings', {
          signal: controller.signal,
          cache: 'no-store',
        });

        if (!response.ok) throw new Error('Unable to load underlyings.');

        const data = (await response.json()) as UnderlyingsResponse;

        setUnderlyings(data.underlyings);

        if (data.underlyings.length > 0) {
          setUnderlyingSymbol(data.underlyings[0].symbol);
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : 'Unable to load underlyings.');
        }
      } finally {
        if (!controller.signal.aborted) setLoadingUnderlyings(false);
      }
    }

    void loadUnderlyings();

    return () => controller.abort();
  }, []);

  // Load expiries whenever the underlying changes.
  useEffect(() => {
    if (!underlyingSymbol) {
      setExpiries([]);
      setExpiry('');
      return;
    }

    const controller = new AbortController();

    async function loadExpiries() {
      try {
        setLoadingExpiries(true);
        setError('');
        setExpiry('');
        setContracts([]);
        setContractId('');

        const params = new URLSearchParams({
          underlying_symbol: underlyingSymbol,
        });

        const response = await fetch(`/api/options/contracts/expiries?${params}`, {
          signal: controller.signal,
          cache: 'no-store',
        });

        if (!response.ok) throw new Error('Unable to load expiries.');

        const data = (await response.json()) as ExpiriesResponse;

        setExpiries(data.expiries);
        if (data.expiries.length > 0) {
          setExpiry(data.expiries[0]);
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : 'Unable to load expiries.');
        }
      } finally {
        if (!controller.signal.aborted) setLoadingExpiries(false);
      }
    }

    void loadExpiries();

    return () => controller.abort();
  }, [underlyingSymbol]);

  // Load contracts whenever underlying, expiry or option type changes.
  useEffect(() => {
    if (!underlyingSymbol || !expiry) {
      setContracts([]);
      setContractId('');
      return;
    }

    const controller = new AbortController();

    async function loadContracts() {
      try {
        setLoadingContracts(true);
        setError('');
        setContracts([]);
        setContractId('');

        const params = new URLSearchParams({
          underlying_symbol: underlyingSymbol,
          expiry,
          option_type: optionType,
        });

        const response = await fetch(`/api/options/contracts?${params}`, {
          signal: controller.signal,
          cache: 'no-store',
        });

        if (!response.ok) throw new Error('Unable to load option contracts.');

        const data = (await response.json()) as ContractsResponse;

        setContracts(data.contracts);

        const firstTradable = data.contracts.find((contract) => contract.tradable);

        if (firstTradable) {
          setContractId(String(firstTradable.id));
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : 'Unable to load contracts.');
        }
      } finally {
        if (!controller.signal.aborted) setLoadingContracts(false);
      }
    }

    void loadContracts();

    return () => controller.abort();
  }, [underlyingSymbol, expiry, optionType]);

  const selectedContract = contracts.find((contract) => String(contract.id) === contractId);

  useEffect(() => {
    onContractSelected(selectedContract ?? null);
  }, [selectedContract, onContractSelected]);

  return (
    <section className="space-y-5 rounded-xl border bg-white p-5 shadow-sm">
      <div>
        <h2 className="text-lg font-semibold">Options Contract Selector</h2>
        <p className="mt-1 text-sm text-gray-500">
          Select an underlying, expiry and option contract.
        </p>
      </div>

      {error && <p className="rounded-md bg-red-50 p-3 text-sm text-red-600">{error}</p>}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <label className="mb-2 block text-sm font-medium">Underlying</label>
          <select
            value={underlyingSymbol}
            onChange={(event) => setUnderlyingSymbol(event.target.value)}
            disabled={loadingUnderlyings || underlyings.length === 0}
            className="w-full rounded-md border p-2 text-sm"
          >
            {loadingUnderlyings && <option value="">Loading...</option>}
            {underlyings.map((item) => (
              <option key={item.id} value={item.symbol}>
                {item.symbol}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-2 block text-sm font-medium">Expiry</label>
          <select
            value={expiry}
            onChange={(event) => setExpiry(event.target.value)}
            disabled={loadingExpiries || expiries.length === 0}
            className="w-full rounded-md border p-2 text-sm"
          >
            {loadingExpiries && <option value="">Loading...</option>}
            {expiries.map((date) => (
              <option key={date} value={date}>
                {date}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-2 block text-sm font-medium">Option Type</label>
          <select
            value={optionType}
            onChange={(event) => setOptionType(event.target.value as 'CE' | 'PE')}
            className="w-full rounded-md border p-2 text-sm"
          >
            <option value="CE">Call (CE)</option>
            <option value="PE">Put (PE)</option>
          </select>
        </div>

        <div>
          <label className="mb-2 block text-sm font-medium">Contract</label>
          <select
            value={contractId}
            onChange={(event) => setContractId(event.target.value)}
            disabled={loadingContracts || contracts.length === 0}
            className="w-full rounded-md border p-2 text-sm"
          >
            {loadingContracts && <option value="">Loading...</option>}
            {!loadingContracts && contracts.length === 0 && (
              <option value="">No contracts available</option>
            )}
            {contracts.map((contract) => (
              <option key={contract.id} value={String(contract.id)} disabled={!contract.tradable}>
                {contract.strike_price} — {contract.symbol}
                {!contract.tradable ? ' (Not tradable)' : ''}
              </option>
            ))}
          </select>
        </div>
      </div>

      {loadingContracts && <p className="text-sm text-gray-500">Loading contracts...</p>}

      {selectedContract && (
        <div className="grid gap-3 rounded-lg bg-gray-50 p-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <p className="text-xs text-gray-500">Selected Symbol</p>
            <p className="mt-1 font-semibold">{selectedContract.symbol}</p>
          </div>

          <div>
            <p className="text-xs text-gray-500">Strike Price</p>
            <p className="mt-1 font-semibold">{selectedContract.strike_price}</p>
          </div>

          <div>
            <p className="text-xs text-gray-500">Lot Size</p>
            <p className="mt-1 font-semibold">{selectedContract.lot_size}</p>
          </div>

          <div>
            <p className="text-xs text-gray-500">Tick Size</p>
            <p className="mt-1 font-semibold">{selectedContract.tick_size}</p>
          </div>
        </div>
      )}

      {selectedContract && (
        <p className="text-xs text-gray-500">
          Contract ID: {selectedContract.id} ·{' '}
          {selectedContract.tradable ? 'Tradable' : 'Not tradable'}
        </p>
      )}
    </section>
  );
}
