import { useEffect, useState } from 'react';
import axios from 'axios';
import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import { FlaskConical, Info } from 'lucide-react';
import LiveVsBacktest from './LiveVsBacktest';

const baseURL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';
const GAIN = '#22c55e';
const LOSS = '#ef4444';
const LINE = '#6366f1';
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/**
 * Signed dollar text, e.g. "+$1,234" or "-$56".
 * @param {number} value Amount in USD.
 * @returns {string} Formatted amount.
 */
const usd = (value) => `${value >= 0 ? '+' : '-'}$${Math.abs(value).toLocaleString(undefined, { maximumFractionDigits: 0 })}`;

/**
 * Short month label such as "Oct 23".
 * @param {string} month Month as YYYY-MM.
 * @returns {string} Label.
 */
const monthLabel = (month) => `${MONTHS[Number(month.slice(5, 7)) - 1]} ${month.slice(2, 4)}`;

/**
 * Tailwind text colour for a signed amount.
 * @param {number} value Amount.
 * @returns {string} Class names.
 */
const tone = (value) => (value >= 0 ? 'text-green-500' : 'text-red-500');

/**
 * Load the saved backtest report of a bot.
 * @param {string} bot Report slug.
 * @returns {{data: object|null, error: string|null}}
 */
const useReport = (bot) => {
  const [state, setState] = useState({ data: null, error: null });
  useEffect(() => {
    let live = true;
    axios.get(`${baseURL}/backtest-report/${bot}/`)
      .then((res) => live && setState({ data: res.data, error: null }))
      .catch((err) => live && setState({ data: null, error: err.response?.data?.detail || err.message }));
    return () => { live = false; };
  }, [bot]);
  return state;
};

/**
 * One headline number.
 * @param {object} props
 * @param {string} props.label Caption.
 * @param {string} props.value Main value.
 * @param {string} [props.sub] Small text under the value.
 * @param {string} [props.valueClass] Value colour classes.
 * @returns {JSX.Element}
 */
const Stat = ({ label, value, sub, valueClass = 'text-gray-900 dark:text-white' }) => (
  <div className="bg-white dark:bg-gray-800/50 border border-gray-200 dark:border-gray-700 rounded-lg p-3">
    <div className="text-xs text-gray-500 dark:text-gray-400">{label}</div>
    <div className={`text-lg font-bold ${valueClass}`}>{value}</div>
    {sub && <div className="text-[11px] text-gray-500">{sub}</div>}
  </div>
);

/**
 * Headline tiles of the report.
 * @param {object} props
 * @param {object} props.summary Report summary.
 * @returns {JSX.Element}
 */
const SummaryTiles = ({ summary: s }) => (
  <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
    <Stat label="Total P/L" value={usd(s.total_pnl)} valueClass={tone(s.total_pnl)} sub={`${s.trades.toLocaleString()} trades · ${s.trades_per_week}/week`} />
    <Stat label="Win rate" value={`${s.win_rate}%`} sub={s.avg_r != null ? `avg ${s.avg_r >= 0 ? '+' : ''}${s.avg_r}R per trade` : `avg ${usd(s.avg_pnl)} per trade`} />
    <Stat label="Max drawdown" value={`-$${Math.round(s.max_drawdown).toLocaleString()}`} valueClass="text-red-500" sub="worst peak-to-trough" />
    <Stat label="Months up" value={`${s.months_up} / ${s.months}`}
      sub={`best ${monthLabel(s.best_month.month)} ${usd(s.best_month.pnl)} · worst ${monthLabel(s.worst_month.month)} ${usd(s.worst_month.pnl)}`} />
  </div>
);

/**
 * Hover card for the monthly charts.
 * @param {object} props Recharts tooltip props.
 * @returns {JSX.Element|null}
 */
const MonthTooltip = ({ active, payload }) => {
  if (!active || !payload?.length) return null;
  const m = payload[0].payload;
  return (
    <div className="rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 px-3 py-2 text-xs shadow">
      <div className="font-semibold text-gray-900 dark:text-white mb-1">{monthLabel(m.month)}</div>
      <div className="text-gray-600 dark:text-gray-300">P/L <span className={tone(m.pnl)}>{usd(m.pnl)}</span></div>
      <div className="text-gray-600 dark:text-gray-300">Cumulative {usd(m.cum_pnl)}</div>
      <div className="text-gray-600 dark:text-gray-300">{m.trades} trades{m.win_rate != null ? ` · ${m.win_rate}% win` : ''}</div>
    </div>
  );
};

const AXIS = { fontSize: 11, fill: '#9ca3af' };

/**
 * Chart card wrapper.
 * @param {object} props
 * @param {string} props.title Card title.
 * @param {React.ReactNode} props.children Chart.
 * @returns {JSX.Element}
 */
const ChartCard = ({ title, children }) => (
  <div className="bg-white dark:bg-gray-800/50 border border-gray-200 dark:border-gray-700 rounded-lg p-4">
    <h3 className="text-sm font-semibold text-gray-900 dark:text-white mb-3">{title}</h3>
    <div className="h-56">{children}</div>
  </div>
);

/**
 * Monthly P/L bars, green for gains and red for losses.
 * @param {object} props
 * @param {object[]} props.months Month rows.
 * @returns {JSX.Element}
 */
const MonthlyBars = ({ months }) => (
  <ChartCard title="Monthly P/L">
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={months} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="#374151" strokeOpacity={0.25} />
        <XAxis dataKey="month" tickFormatter={monthLabel} tick={AXIS} interval="preserveStartEnd" minTickGap={18} />
        <YAxis tick={AXIS} tickFormatter={(v) => `$${v}`} width={56} />
        <ReferenceLine y={0} stroke="#9ca3af" />
        <Tooltip content={<MonthTooltip />} cursor={{ fill: 'rgba(148,163,184,0.12)' }} />
        <Bar dataKey="pnl" radius={[4, 4, 4, 4]} maxBarSize={18}>
          {months.map((m) => <Cell key={m.month} fill={m.pnl >= 0 ? GAIN : LOSS} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  </ChartCard>
);

/**
 * Cumulative P/L line over the backtest.
 * @param {object} props
 * @param {object[]} props.months Month rows.
 * @returns {JSX.Element}
 */
const CumulativeLine = ({ months }) => (
  <ChartCard title="Cumulative P/L">
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={months} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="#374151" strokeOpacity={0.25} />
        <XAxis dataKey="month" tickFormatter={monthLabel} tick={AXIS} interval="preserveStartEnd" minTickGap={18} />
        <YAxis tick={AXIS} tickFormatter={(v) => `$${v}`} width={56} />
        <ReferenceLine y={0} stroke="#9ca3af" />
        <Tooltip content={<MonthTooltip />} />
        <Line type="monotone" dataKey="cum_pnl" stroke={LINE} strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
      </LineChart>
    </ResponsiveContainer>
  </ChartCard>
);

/**
 * Yearly totals table.
 * @param {object} props
 * @param {object[]} props.years Year rows.
 * @returns {JSX.Element}
 */
const YearTable = ({ years }) => (
  <div className="bg-white dark:bg-gray-800/50 border border-gray-200 dark:border-gray-700 rounded-lg overflow-x-auto">
    <table className="w-full text-sm">
      <thead className="bg-gray-100 dark:bg-gray-800/70 text-xs text-gray-500 dark:text-gray-400 uppercase">
        <tr>
          <th className="px-3 py-2 text-left">Year</th><th className="px-3 py-2 text-right">Trades</th>
          <th className="px-3 py-2 text-right">Win rate</th><th className="px-3 py-2 text-right">Months up</th>
          <th className="px-3 py-2 text-right">P/L</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-gray-200 dark:divide-gray-700">
        {years.map((y) => (
          <tr key={y.year}>
            <td className="px-3 py-2 font-medium text-gray-900 dark:text-white">{y.year}</td>
            <td className="px-3 py-2 text-right text-gray-700 dark:text-gray-300">{y.trades}</td>
            <td className="px-3 py-2 text-right text-gray-700 dark:text-gray-300">{y.win_rate != null ? `${y.win_rate}%` : '—'}</td>
            <td className="px-3 py-2 text-right text-gray-700 dark:text-gray-300">{y.months_up} / {y.months}</td>
            <td className={`px-3 py-2 text-right font-semibold ${tone(y.pnl)}`}>{usd(y.pnl)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);

/**
 * Month-by-month table, newest first.
 * @param {object} props
 * @param {object[]} props.months Month rows.
 * @returns {JSX.Element}
 */
const MonthTable = ({ months }) => (
  <div className="bg-white dark:bg-gray-800/50 border border-gray-200 dark:border-gray-700 rounded-lg overflow-x-auto">
    <table className="w-full text-sm">
      <thead className="bg-gray-100 dark:bg-gray-800/70 text-xs text-gray-500 dark:text-gray-400 uppercase">
        <tr>
          <th className="px-3 py-2 text-left">Month</th><th className="px-3 py-2 text-right">Trades</th>
          <th className="px-3 py-2 text-right">Wins</th><th className="px-3 py-2 text-right">Win rate</th>
          <th className="px-3 py-2 text-right">P/L</th><th className="px-3 py-2 text-right">Cumulative</th>
          <th className="px-3 py-2 text-right">Drawdown</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-gray-200 dark:divide-gray-700">
        {[...months].reverse().map((m) => (
          <tr key={m.month}>
            <td className="px-3 py-2 font-medium text-gray-900 dark:text-white">{monthLabel(m.month)}</td>
            <td className="px-3 py-2 text-right text-gray-700 dark:text-gray-300">{m.trades}</td>
            <td className="px-3 py-2 text-right text-gray-700 dark:text-gray-300">{m.wins}</td>
            <td className="px-3 py-2 text-right text-gray-700 dark:text-gray-300">{m.win_rate != null ? `${m.win_rate}%` : '—'}</td>
            <td className={`px-3 py-2 text-right font-semibold ${tone(m.pnl)}`}>{usd(m.pnl)}</td>
            <td className={`px-3 py-2 text-right ${tone(m.cum_pnl)}`}>{usd(m.cum_pnl)}</td>
            <td className="px-3 py-2 text-right text-gray-500">{m.drawdown > 0 ? `-$${Math.round(m.drawdown).toLocaleString()}` : '—'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);

/**
 * Monthly backtest report of a bot: tiles, charts, year and month tables.
 * @param {object} props
 * @param {string} props.bot Report slug.
 * @returns {JSX.Element}
 */
const BacktestReport = ({ bot }) => {
  const { data, error } = useReport(bot);
  if (error) return <div className="p-4 text-red-500 text-sm">Could not load the backtest report: {error}</div>;
  if (!data) return <div className="p-4 text-gray-500 text-sm">Loading backtest report…</div>;

  return (
    <div className="space-y-4">
      <div className="flex items-start gap-2">
        <FlaskConical className="w-5 h-5 text-indigo-500 mt-0.5" />
        <div>
          <h2 className="text-base font-semibold text-gray-900 dark:text-white">Backtest · {monthLabel(data.period.start)} – {monthLabel(data.period.end)}</h2>
          <p className="text-xs text-gray-500 dark:text-gray-400">Simulated with the bot's live settings · P/L booked in the month a trade closes</p>
        </div>
      </div>
      <LiveVsBacktest live={data.live} />
      <SummaryTiles summary={data.summary} />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <MonthlyBars months={data.months} />
        <CumulativeLine months={data.months} />
      </div>
      <YearTable years={data.years} />
      <MonthTable months={data.months} />
      <div className="flex items-start gap-2 text-xs text-gray-500 dark:text-gray-400 bg-gray-50 dark:bg-gray-800/40 rounded-lg p-3">
        <Info className="w-4 h-4 flex-shrink-0 mt-0.5" />
        <ul className="space-y-0.5">
          {data.assumptions.map((line) => <li key={line}>{line}</li>)}
          <li>Past results do not guarantee future results.</li>
        </ul>
      </div>
    </div>
  );
};

export default BacktestReport;
