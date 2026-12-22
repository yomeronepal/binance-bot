import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import axios from 'axios';
import {
  Activity, BookOpen, Clock, Globe, LogIn, LogOut, RefreshCw, Settings2, Shield, Signal, TrendingUp,
} from 'lucide-react';

const baseURL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';

const SECTION_ICONS = { trend: TrendingUp, entry: LogIn, exit: LogOut, risk: Shield };

/**
 * Load the strategy guide of one bot.
 * @param {string} bot Bot slug.
 * @returns {{data: object|null, loading: boolean, error: string|null, refresh: Function}}
 */
const useGuide = (bot) => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await axios.get(`${baseURL}/strategy-guide/${bot}/`);
      setData(res.data);
    } catch (err) {
      setError(err.response?.data?.detail || err.message);
    } finally {
      setLoading(false);
    }
  }, [bot]);

  useEffect(() => { refresh(); }, [refresh]);

  return { data, loading, error, refresh };
};

/**
 * Small rounded label.
 * @param {object} props
 * @param {string} props.tone Tailwind colour classes.
 * @param {React.ReactNode} props.children Label content.
 * @returns {JSX.Element}
 */
const Chip = ({ tone, children }) => (
  <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-semibold ${tone}`}>{children}</span>
);

/**
 * Title block with status chips and page links.
 * @param {object} props
 * @param {object} props.guide Guide data.
 * @param {boolean} props.loading Whether a reload is running.
 * @param {Function} props.onRefresh Reload handler.
 * @returns {JSX.Element}
 */
const Header = ({ guide, loading, onRefresh }) => (
  <div className="flex flex-col md:flex-row md:items-start md:justify-between gap-4">
    <div>
      <div className="flex items-center gap-2 flex-wrap">
        <BookOpen className="w-6 h-6 text-indigo-500" />
        <h1 className="text-2xl font-bold text-gray-900 dark:text-white">{guide.title}</h1>
        <Chip tone={guide.enabled ? 'bg-green-500/15 text-green-500' : 'bg-gray-500/15 text-gray-400'}>
          {guide.enabled ? 'Running' : 'Stopped'}
        </Chip>
        <Chip tone="bg-amber-500/15 text-amber-500">{guide.mode}</Chip>
      </div>
      <div className="mt-1 text-sm text-gray-500 dark:text-gray-400">{guide.timeframe} · {guide.market}</div>
    </div>
    <div className="flex items-center gap-2 flex-wrap">
      {guide.links?.signals && (
        <Link to={guide.links.signals} className="flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-200 hover:bg-gray-200 dark:hover:bg-gray-700">
          <Signal className="w-4 h-4" /> Signals
        </Link>
      )}
      {guide.links?.performance && (
        <Link to={guide.links.performance} className="flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-200 hover:bg-gray-200 dark:hover:bg-gray-700">
          <Activity className="w-4 h-4" /> Performance
        </Link>
      )}
      <button onClick={onRefresh} disabled={loading}
        className="flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm bg-indigo-600 hover:bg-indigo-700 text-white disabled:opacity-50">
        <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} /> Refresh
      </button>
    </div>
  </div>
);

/**
 * Summary, universe and schedule card.
 * @param {object} props
 * @param {object} props.guide Guide data.
 * @returns {JSX.Element}
 */
const Overview = ({ guide }) => (
  <div className="bg-white dark:bg-gray-800/50 border border-gray-200 dark:border-gray-700 rounded-lg p-4 space-y-3">
    <p className="text-sm text-gray-700 dark:text-gray-200 leading-relaxed">{guide.summary}</p>
    <div className="flex items-start gap-2 text-xs text-gray-600 dark:text-gray-300">
      <Globe className="w-4 h-4 mt-0.5 flex-shrink-0 text-indigo-400" />
      <span><span className="font-semibold">Universe:</span> {guide.universe}</span>
    </div>
    <div className="flex items-start gap-2 text-xs text-gray-600 dark:text-gray-300">
      <Clock className="w-4 h-4 mt-0.5 flex-shrink-0 text-indigo-400" />
      <span><span className="font-semibold">Schedule:</span> {guide.schedule.join(' · ')}</span>
    </div>
  </div>
);

/**
 * One rules card.
 * @param {object} props
 * @param {{title: string, icon: string, items: string[]}} props.section Rules section.
 * @returns {JSX.Element}
 */
const RuleCard = ({ section }) => {
  const Icon = SECTION_ICONS[section.icon] || BookOpen;
  return (
    <div className="bg-white dark:bg-gray-800/50 border border-gray-200 dark:border-gray-700 rounded-lg p-4">
      <div className="flex items-center gap-2 mb-3">
        <Icon className="w-4 h-4 text-indigo-500" />
        <h2 className="text-sm font-semibold text-gray-900 dark:text-white">{section.title}</h2>
      </div>
      <ul className="space-y-1.5">
        {section.items.map((item) => (
          <li key={item} className="flex gap-2 text-sm text-gray-700 dark:text-gray-300">
            <span className="mt-2 w-1.5 h-1.5 rounded-full bg-indigo-400 flex-shrink-0" />
            <span>{item}</span>
          </li>
        ))}
      </ul>
    </div>
  );
};

/**
 * Config rows of one group.
 * @param {object} props
 * @param {{title: string, rows: object[]}} props.group Config group.
 * @param {string[]} props.columns Value column titles.
 * @returns {JSX.Element}
 */
const ConfigGroup = ({ group, columns }) => (
  <>
    <tr className="bg-gray-50 dark:bg-gray-800/70">
      <td colSpan={columns.length + 1} className="px-3 py-2 text-xs font-semibold uppercase tracking-wide text-gray-500 dark:text-gray-400">
        {group.title}
      </td>
    </tr>
    {group.rows.map((row) => (
      <tr key={row.key} className="border-t border-gray-100 dark:border-gray-700/60">
        <td className="px-3 py-2 align-top">
          <div className="text-sm text-gray-800 dark:text-gray-200">{row.label}</div>
          {row.help && <div className="text-[11px] text-gray-500 dark:text-gray-500">{row.help}</div>}
        </td>
        {row.values.map((value, i) => (
          <td key={columns[i]} className="px-3 py-2 align-top font-mono text-xs text-gray-900 dark:text-white break-words max-w-md">
            {value}
          </td>
        ))}
      </tr>
    ))}
  </>
);

/**
 * Live configuration table.
 * @param {object} props
 * @param {{columns: string[], groups: object[]}} props.config Config data.
 * @returns {JSX.Element}
 */
const ConfigTable = ({ config }) => (
  <div className="bg-white dark:bg-gray-800/50 border border-gray-200 dark:border-gray-700 rounded-lg overflow-hidden">
    <div className="flex items-center gap-2 px-4 py-3 border-b border-gray-200 dark:border-gray-700">
      <Settings2 className="w-4 h-4 text-indigo-500" />
      <h2 className="text-sm font-semibold text-gray-900 dark:text-white">Live configuration</h2>
      <span className="text-xs text-gray-500">read-only · loaded from the database</span>
    </div>
    <div className="overflow-x-auto">
      <table className="w-full">
        <thead>
          <tr className="text-left text-xs text-gray-500 dark:text-gray-400">
            <th className="px-3 py-2 font-medium">Setting</th>
            {config.columns.map((col) => <th key={col} className="px-3 py-2 font-medium">{col}</th>)}
          </tr>
        </thead>
        <tbody>
          {config.groups.map((group) => <ConfigGroup key={group.title} group={group} columns={config.columns} />)}
        </tbody>
      </table>
    </div>
  </div>
);

/**
 * Strategy guide and live config of one bot, picked by the :bot route param.
 * @returns {JSX.Element}
 */
const StrategyGuide = () => {
  const { bot } = useParams();
  const { data, loading, error, refresh } = useGuide(bot);

  if (error) return <div className="p-6 text-red-500">Could not load the strategy guide: {error}</div>;
  if (!data) return <div className="p-6 text-gray-500">Loading strategy guide…</div>;

  return (
    <div className="p-4 md:p-6 space-y-4 max-w-7xl mx-auto">
      <Header guide={data} loading={loading} onRefresh={refresh} />
      <Overview guide={data} />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {data.sections.map((section) => <RuleCard key={section.title} section={section} />)}
      </div>
      <ConfigTable config={data.config} />
    </div>
  );
};

export default StrategyGuide;
