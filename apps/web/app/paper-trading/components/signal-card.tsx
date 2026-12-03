
import { LatestSignal } from "@/lib/api/paper-trading";

interface SignalCardProps {
  signal: LatestSignal;
}

const formatPrice = (value: number | null) =>
  value == null
    ? "—"
    : `₹${value.toLocaleString("en-IN", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })}`;

const breakdownLabels = {
  price_action: "Price Action",
  trend: "Trend",
  volume: "Volume",
  vwap: "VWAP",
} as const;

export function SignalCard({ signal }: SignalCardProps) {
  const isBuy = signal.signal === "BUY";
  const isSell = signal.signal === "SELL";

  const signalColor = isBuy
    ? "text-green-600 bg-green-50"
    : isSell
      ? "text-red-600 bg-red-50"
      : "text-gray-600 bg-gray-100";

  return (
    <section className="space-y-5 rounded-xl shadow-lg bg-white p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Latest Trading Signal</h2>
          <p className="text-sm text-gray-500">{signal.symbol} · {signal.interval}</p>
        </div>

        <span className={`rounded-full px-4 py-2 text-sm font-semibold ${signalColor}`}>
          {signal.signal}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <div>
          <p className="text-sm text-gray-500">Buy Score</p>
          <p className="text-xl font-semibold text-green-600">
            {signal.buy_score}
          </p>
        </div>

        <div>
          <p className="text-sm text-gray-500">Sell Score</p>
          <p className="text-xl font-semibold text-red-600">
            {signal.sell_score}
          </p>
        </div>

        <div>
          <p className="text-sm text-gray-500">Entry Price</p>
          <p className="text-lg font-semibold">
            {formatPrice(signal.entry_price)}
          </p>
        </div>

        <div>
          <p className="text-sm text-gray-500">Risk / Reward</p>
          <p className="text-lg font-semibold">
            {signal.risk_reward_ratio
              ? `1:${signal.risk_reward_ratio}`
              : "—"}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-lg bg-red-50 p-4">
          <p className="text-sm text-gray-600">Stop Loss</p>
          <p className="text-lg font-semibold text-red-600">
            {formatPrice(signal.stop_loss)}
          </p>
        </div>

        <div className="rounded-lg bg-green-50 p-4">
          <p className="text-sm text-gray-600">Target Price</p>
          <p className="text-lg font-semibold text-green-600">
            {formatPrice(signal.target_price)}
          </p>
        </div>
      </div>

      <div>
        <h3 className="mb-3 font-semibold">Score Breakdown</h3>

        <div className="space-y-4">
          {(Object.keys(breakdownLabels) as Array<keyof typeof breakdownLabels>)
            .map((key) => {
              const item = signal.breakdown[key];

              return (
                <div key={key}>
                  <div className="mb-1 flex justify-between text-sm">
                    <span>{breakdownLabels[key]}</span>
                    <span className="text-gray-500">
                      Buy: {item.buy} / Sell: {item.sell} / Max: {item.max}
                    </span>
                  </div>

                  <div className="flex h-2 overflow-hidden rounded-full bg-gray-100">
                    <div
                      className="bg-green-500"
                      style={{ width: `${(item.buy / item.max) * 100}%` }}
                    />
                    <div
                      className="bg-red-500"
                      style={{ width: `${(item.sell / item.max) * 100}%` }}
                    />
                  </div>
                </div>
              );
            })}
        </div>
      </div>

      <div>
        <h3 className="mb-3 font-semibold">Technical Indicators</h3>

        <div className="grid grid-cols-2 gap-4 md:grid-cols-3">
          <Indicator label="EMA 20" value={signal.indicators.ema20} />
          <Indicator label="EMA 50" value={signal.indicators.ema50} />
          <Indicator label="VWAP" value={signal.indicators.vwap} />
          <Indicator label="ATR 14" value={signal.indicators.atr14} />
          <Indicator
            label="Average Volume"
            value={signal.indicators.average_volume_20}
          />
          <div>
            <p className="text-xs text-gray-500">Volume Confirmed</p>
            <p className="font-medium">
              {signal.volume_confirmed ? "Yes" : "No"}
            </p>
          </div>
        </div>
      </div>

      <p className="text-xs text-gray-500">
        Signal candle: {new Date(signal.timestamp).toLocaleString("en-IN")}
      </p>
    </section>
  );
}

function Indicator({
  label,
  value,
}: {
  label: string;
  value: number;
}) {
  return (
    <div>
      <p className="text-xs text-gray-500">{label}</p>
      <p className="font-medium">
        {value.toLocaleString("en-IN", {
          maximumFractionDigits: 2,
        })}
      </p>
    </div>
  );
}
