import { PauseCircle, PlayCircle, Gauge } from 'lucide-react';

const STYLES = {
  paused: 'bg-amber-500/10 border-amber-500/40 text-amber-800 dark:text-amber-200',
  trading: 'bg-emerald-500/10 border-emerald-500/30 text-emerald-800 dark:text-emerald-200',
  off: 'bg-gray-500/10 border-gray-500/30 text-gray-700 dark:text-gray-300',
};

/**
 * Format a dollar figure with a sign.
 * @param {number} value Amount in USD.
 * @returns {string} Text such as "+$8,931".
 */
const usd = (value) => `${value < 0 ? '-' : '+'}$${Math.abs(value).toLocaleString()}`;

/**
 * Pick the display state of the pause.
 * @param {object} pause vol_pause block from the scan-health endpoint.
 * @returns {string} One of "off", "paused" or "trading".
 */
const stateOf = (pause) => {
  if (!pause.enabled) return 'off';
  return pause.paused ? 'paused' : 'trading';
};

/**
 * Headline for the current state.
 * @param {object} pause vol_pause block.
 * @param {string} state Display state.
 * @returns {string} Headline text.
 */
const headline = (pause, state) => {
  const vol = pause.btc_vol30_pct == null ? 'unknown' : `${pause.btc_vol30_pct}%`;
  if (state === 'off') return `Volatility pause off. BTC 30-day volatility ${vol}.`;
  if (state === 'paused') {
    return `Paused: BTC 30-day volatility ${vol} is above ${pause.max_pct}%. No new day trades until it falls below; open trades run to their stop or target.`;
  }
  return `Trading: BTC 30-day volatility ${vol} is below the ${pause.max_pct}% pause limit.`;
};

/**
 * Bar gauge of volatility against the limit.
 * @param {object} props Component props.
 * @param {number|null} props.vol Current volatility in % a year.
 * @param {number} props.limit Pause limit in % a year.
 * @returns {JSX.Element|null} Gauge, or nothing without a reading.
 */
const VolGauge = ({ vol, limit }) => {
  if (vol == null) return null;
  const scale = Math.max(limit * 2, vol);
  const width = Math.min(100, (vol / scale) * 100);
  const mark = (limit / scale) * 100;
  return (
    <div className="relative mt-2 h-2 w-full rounded-full bg-gray-300/40 dark:bg-gray-700">
      <div className={`h-2 rounded-full ${vol > limit ? 'bg-amber-500' : 'bg-emerald-500'}`} style={{ width: `${width}%` }} />
      <div className="absolute -top-1 h-4 w-0.5 bg-gray-700 dark:bg-gray-200" style={{ left: `${mark}%` }} title={`Pause limit ${limit}%`} />
    </div>
  );
};

/**
 * Status of the day-trade volatility pause with its backtest evidence.
 * @param {object} props Component props.
 * @param {object} props.pause vol_pause block from the scan-health endpoint.
 * @returns {JSX.Element|null} Status card, or nothing without data.
 */
const VolPauseStatus = ({ pause }) => {
  if (!pause) return null;
  const state = stateOf(pause);
  const Icon = { paused: PauseCircle, trading: PlayCircle, off: Gauge }[state];
  const bt = pause.backtest || {};
  const skipped = pause.skipped_30d || {};
  return (
    <div className={`mb-4 rounded-lg border px-3 py-2 text-xs sm:text-sm ${STYLES[state]}`}>
      <div className="flex items-start gap-2">
        <Icon className="w-4 h-4 mt-0.5 flex-shrink-0" />
        <span className="font-medium">{headline(pause, state)}</span>
      </div>
      <VolGauge vol={pause.btc_vol30_pct} limit={pause.max_pct} />
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 opacity-90">
        <span>Signals skipped (30d): {skipped.count ?? 0}</span>
        {bt.pnl_with != null && (
          <span>
            Backtest {bt.period}: {usd(bt.pnl_without)} → {usd(bt.pnl_with)}, worst drop ${bt.drawdown_without.toLocaleString()} → ${bt.drawdown_with.toLocaleString()}, about {bt.signals_skipped_pct}% of signals skipped
          </span>
        )}
      </div>
    </div>
  );
};

export default VolPauseStatus;
