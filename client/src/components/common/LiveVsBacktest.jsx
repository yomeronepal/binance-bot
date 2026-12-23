import { AlertTriangle, CheckCircle2, TrendingDown, TrendingUp } from 'lucide-react';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const VERDICTS = {
  within: { label: 'In range', icon: CheckCircle2, tone: 'bg-green-500/15 text-green-500' },
  above: { label: 'Above range', icon: TrendingUp, tone: 'bg-blue-500/15 text-blue-400' },
  below: { label: 'Below range', icon: TrendingDown, tone: 'bg-red-500/15 text-red-500' },
};

/**
 * Format a value by its unit.
 * @param {number} value Number to show.
 * @param {string} unit 'usd', 'pct' or 'count'.
 * @returns {string} Formatted text.
 */
const fmt = (value, unit) => {
  if (unit === 'pct') return `${value.toFixed(1)}%`;
  if (unit === 'count') return Math.round(value).toLocaleString();
  const sign = value < 0 ? '-' : '';
  return `${sign}$${Math.abs(value).toLocaleString(undefined, { maximumFractionDigits: 2 })}`;
};

/**
 * Short month label such as "Dec 26".
 * @param {string} month Month as YYYY-MM.
 * @returns {string} Label.
 */
const monthLabel = (month) => `${MONTHS[Number(month.slice(5, 7)) - 1]} ${month.slice(2, 4)}`;

/**
 * Verdict chip with icon and text.
 * @param {object} props
 * @param {string} props.verdict 'within', 'above' or 'below'.
 * @returns {JSX.Element}
 */
const VerdictChip = ({ verdict }) => {
  const v = VERDICTS[verdict] || VERDICTS.within;
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-semibold ${v.tone}`}>
      <v.icon className="w-3 h-3" /> {v.label}
    </span>
  );
};

/**
 * Horizontal range track: expected range, expected tick and live dot.
 * @param {object} props
 * @param {object} props.row Metric row with live, expected, low, high.
 * @returns {JSX.Element}
 */
const RangeTrack = ({ row }) => {
  const lo = Math.min(row.low, row.live);
  const hi = Math.max(row.high, row.live);
  const span = hi - lo || 1;
  const pos = (v) => `${((v - lo) / span) * 100}%`;
  const dot = row.verdict === 'within' ? 'bg-green-500' : row.verdict === 'above' ? 'bg-blue-400' : 'bg-red-500';
  return (
    <div className="relative h-4 w-full min-w-[120px]" title={`Expected ${fmt(row.low, row.unit)} to ${fmt(row.high, row.unit)}`}>
      <div className="absolute top-1/2 -translate-y-1/2 h-1.5 rounded-full bg-gray-200 dark:bg-gray-700 inset-x-0" />
      <div className="absolute top-1/2 -translate-y-1/2 h-1.5 rounded-full bg-indigo-400/40"
        style={{ left: pos(row.low), width: `calc(${pos(row.high)} - ${pos(row.low)})` }} />
      <div className="absolute top-0 h-4 w-0.5 bg-indigo-400" style={{ left: pos(row.expected) }} />
      <div className={`absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3 h-3 rounded-full ring-2 ring-white dark:ring-gray-900 ${dot}`}
        style={{ left: pos(row.live) }} />
    </div>
  );
};

/**
 * Metric comparison table.
 * @param {object} props
 * @param {object[]} props.metrics Metric rows.
 * @returns {JSX.Element}
 */
const MetricTable = ({ metrics }) => (
  <div className="overflow-x-auto">
    <table className="w-full text-sm">
      <thead className="text-xs text-gray-500 dark:text-gray-400 uppercase">
        <tr>
          <th className="px-3 py-2 text-left">Measure</th><th className="px-3 py-2 text-right">Live</th>
          <th className="px-3 py-2 text-right">Backtest expects</th><th className="px-3 py-2 text-right">Normal range</th>
          <th className="px-3 py-2 w-1/4">Where live sits</th><th className="px-3 py-2 text-right">Verdict</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-gray-200 dark:divide-gray-700">
        {metrics.map((row) => (
          <tr key={row.key}>
            <td className="px-3 py-2 text-gray-800 dark:text-gray-200">{row.label}</td>
            <td className="px-3 py-2 text-right font-semibold text-gray-900 dark:text-white">{fmt(row.live, row.unit)}</td>
            <td className="px-3 py-2 text-right text-gray-600 dark:text-gray-300">{fmt(row.expected, row.unit)}</td>
            <td className="px-3 py-2 text-right text-gray-500 whitespace-nowrap">{fmt(row.low, row.unit)} to {fmt(row.high, row.unit)}</td>
            <td className="px-3 py-2"><RangeTrack row={row} /></td>
            <td className="px-3 py-2 text-right"><VerdictChip verdict={row.verdict} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);

/**
 * Live months next to the backtest's typical month.
 * @param {object} props
 * @param {object[]} props.months Live month rows.
 * @param {{p10: number, median: number, p90: number}} props.typical Backtest month spread.
 * @returns {JSX.Element}
 */
const MonthCompare = ({ months, typical }) => (
  <div className="overflow-x-auto">
    <table className="w-full text-sm">
      <thead className="text-xs text-gray-500 dark:text-gray-400 uppercase">
        <tr>
          <th className="px-3 py-2 text-left">Live month</th><th className="px-3 py-2 text-right">Trades</th>
          <th className="px-3 py-2 text-right">Win rate</th><th className="px-3 py-2 text-right">P/L</th>
          <th className="px-3 py-2 text-right">Typical backtest month</th><th className="px-3 py-2 text-right">Verdict</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-gray-200 dark:divide-gray-700">
        {months.map((m) => (
          <tr key={m.month}>
            <td className="px-3 py-2 font-medium text-gray-900 dark:text-white">{monthLabel(m.month)}</td>
            <td className="px-3 py-2 text-right text-gray-700 dark:text-gray-300">{m.trades}</td>
            <td className="px-3 py-2 text-right text-gray-700 dark:text-gray-300">{m.win_rate}%</td>
            <td className={`px-3 py-2 text-right font-semibold ${m.pnl >= 0 ? 'text-green-500' : 'text-red-500'}`}>{fmt(m.pnl, 'usd')}</td>
            <td className="px-3 py-2 text-right text-gray-500 whitespace-nowrap">
              {fmt(typical.p10, 'usd')} to {fmt(typical.p90, 'usd')} · median {fmt(typical.median, 'usd')}
            </td>
            <td className="px-3 py-2 text-right"><VerdictChip verdict={m.verdict} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);

/**
 * Live paper results checked against the bot's backtest.
 * @param {object} props
 * @param {object|null} props.live Comparison block from the report API.
 * @returns {JSX.Element|null}
 */
const LiveVsBacktest = ({ live }) => {
  if (!live) return null;
  return (
    <div className="bg-white dark:bg-gray-800/50 border border-gray-200 dark:border-gray-700 rounded-lg p-4 space-y-3">
      <div>
        <h3 className="text-sm font-semibold text-gray-900 dark:text-white">Live vs backtest</h3>
        <p className="text-xs text-gray-500 dark:text-gray-400">
          Live paper trading since {live.since} ({live.weeks} weeks, {live.trades} closed trades
          {live.manual_closes ? `, ${live.manual_closes} closed by hand` : ''}). Normal range = where 95% of results
          land if the bot performs like its backtest.
        </p>
      </div>
      {live.small_sample && (
        <div className="flex items-start gap-2 text-xs text-amber-600 dark:text-amber-400 bg-amber-500/10 rounded-lg p-2">
          <AlertTriangle className="w-4 h-4 flex-shrink-0" />
          <span>Only {live.trades} closed trades so far. Ranges are wide until there are at least {live.min_sample}; read early results as noise.</span>
        </div>
      )}
      <MetricTable metrics={live.metrics} />
      {live.months.length > 0 && <MonthCompare months={live.months} typical={live.typical_month} />}
    </div>
  );
};

export default LiveVsBacktest;
