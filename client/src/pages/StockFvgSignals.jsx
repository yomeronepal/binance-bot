import React, { useEffect, useCallback, useState } from 'react';
import axios from 'axios';
import { Signal, RefreshCw, ShieldAlert, ShieldCheck, ShieldOff } from 'lucide-react';
import StockFvgSignalCard from '../components/signals/StockFvgSignalCard';

const baseURL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';

const BANNERS = {
  off: [ShieldOff, 'bg-sky-500/10 border-sky-500/30 text-sky-600 dark:text-sky-400',
    'Market filter is off: buy limits are placed on every signal, whatever SPY is doing.'],
  passed: [ShieldCheck, 'bg-emerald-500/10 border-emerald-500/30 text-emerald-600 dark:text-emerald-400',
    'Market filter passed: SPY closed above its 200-day average, so buy limits were placed.'],
  blocked: [ShieldAlert, 'bg-amber-500/10 border-amber-500/30 text-amber-600 dark:text-amber-400',
    'Market filter active: SPY closed below its 200-day average, so these signals were recorded but no orders were placed.'],
};

const bannerKind = (data) => {
  const filters = Object.values(data?.market_filter || {});
  if (filters.length && filters.every((on) => !on)) return 'off';
  return data?.market_ok ? 'passed' : 'blocked';
};

const MarketBanner = ({ data }) => {
  if (!data?.count) return null;
  const [Icon, style, text] = BANNERS[bannerKind(data)];
  return (
    <div className={`flex items-center gap-2 border rounded-lg p-3 text-sm mb-4 ${style}`}>
      <Icon className="w-4 h-4 shrink-0" />
      <span>{text}</span>
    </div>
  );
};

const EmptyState = () => (
  <div className="bg-white dark:bg-gray-800/30 border border-gray-200 dark:border-gray-700 rounded-lg p-12 text-center shadow-sm">
    <p className="text-gray-500 dark:text-gray-400">No signals yet — the engine scans Mon–Fri at 21:25 UTC, after the US close.</p>
  </div>
);

const useSignals = (day) => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    const query = day ? `?date=${day}` : '';
    try {
      const res = await axios.get(`${baseURL}/stock-fvg/signals/${query}`);
      setData(res.data);
    } catch (err) {
      setError(err.response?.data?.detail || err.message);
    } finally {
      setLoading(false);
    }
  }, [day]);

  return { data, loading, error, refresh };
};

const StockFvgSignals = () => {
  const [day, setDay] = useState('');
  const { data, loading, error, refresh } = useSignals(day);

  useEffect(() => {
    refresh();
    const interval = setInterval(() => { if (!document.hidden) refresh(); }, 60000);
    return () => clearInterval(interval);
  }, [refresh]);

  const signals = data?.signals || [];

  return (
    <div className="min-h-screen bg-gray-50 dark:bg-gradient-to-br dark:from-gray-900 dark:via-gray-800 dark:to-gray-900 px-4 py-4 sm:p-6">
      <div className="max-w-7xl mx-auto">
        <div className="flex items-center justify-between mb-6 gap-3 flex-wrap">
          <div className="flex items-center gap-3">
            <div className="p-3 bg-gradient-to-br from-indigo-100 to-cyan-100 dark:from-indigo-500/20 dark:to-cyan-500/20 rounded-lg border border-indigo-300 dark:border-indigo-500/50">
              <Signal className="w-7 h-7 text-indigo-500 dark:text-indigo-400" />
            </div>
            <div>
              <h1 className="text-xl sm:text-3xl font-bold text-gray-900 dark:text-white">Stock FVG Signals</h1>
              <p className="text-gray-600 dark:text-gray-400 text-xs sm:text-base">
                Daily bullish fair value gaps · {data?.date ? `${data.count} on ${data.date}` : 'deepest gap first'}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <select value={day || data?.date || ''} onChange={(e) => setDay(e.target.value)}
              className="bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 rounded-lg px-3 py-2 text-sm text-gray-900 dark:text-white">
              {(data?.dates || []).map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
            <button onClick={refresh} disabled={loading} className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 rounded-lg text-sm font-medium disabled:opacity-50">
              <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
              <span className="hidden sm:inline">Refresh</span>
            </button>
          </div>
        </div>

        {error && <div className="bg-red-500/10 border border-red-500/30 rounded-lg p-3 text-red-500 text-sm mb-4">{error}</div>}
        <MarketBanner data={data} />

        {signals.length === 0 ? <EmptyState /> : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
            {signals.map((s) => <StockFvgSignalCard key={s.ticker} signal={s} />)}
          </div>
        )}
      </div>
    </div>
  );
};

export default StockFvgSignals;
