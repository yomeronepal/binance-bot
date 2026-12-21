import React, { useEffect, useCallback, useState } from 'react';
import axios from 'axios';
import { Link } from 'react-router-dom';
import { Signal, RefreshCw, ShieldAlert, ShieldCheck } from 'lucide-react';

const baseURL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';

const fmt = (v) => {
  const n = parseFloat(v);
  if (v === null || v === undefined || Number.isNaN(n)) return '—';
  return n.toLocaleString(undefined, { maximumFractionDigits: n >= 1 ? 2 : 6 });
};

const STATUS_STYLES = {
  PENDING: 'bg-blue-500/20 text-blue-500',
  FILLED: 'bg-emerald-500/20 text-emerald-500',
  SKIPPED: 'bg-amber-500/20 text-amber-500',
  EXPIRED: 'bg-gray-400/20 text-gray-400',
};

const STATUS_LABELS = {
  PENDING: 'Order waiting',
  FILLED: 'Filled',
  EXPIRED: 'Expired',
};

const SKIP_LABELS = {
  market_filter: 'Skipped · SPY < 200d',
  ticker_busy: 'Skipped · already in stock',
  slots_full: 'Skipped · 5 open',
  bad_stop: 'Skipped · bad stop',
};

const statusText = (plan) => (plan.status === 'SKIPPED' ? SKIP_LABELS[plan.skip_reason] || 'Skipped' : STATUS_LABELS[plan.status] || plan.status);

const MarketBanner = ({ ok, count }) => {
  if (!count) return null;
  const Icon = ok ? ShieldCheck : ShieldAlert;
  const style = ok
    ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-600 dark:text-emerald-400'
    : 'bg-amber-500/10 border-amber-500/30 text-amber-600 dark:text-amber-400';
  const text = ok
    ? 'Market filter passed: SPY closed above its 200-day average, so buy limits were placed.'
    : 'Market filter active: SPY closed below its 200-day average, so these signals were recorded but no orders were placed.';
  return (
    <div className={`flex items-center gap-2 border rounded-lg p-3 text-sm mb-4 ${style}`}>
      <Icon className="w-4 h-4 shrink-0" />
      <span>{text}</span>
    </div>
  );
};

const PlanCell = ({ plan }) => {
  if (!plan) return <td className="px-3 py-2 text-gray-400 text-xs">—</td>;
  return (
    <td className="px-3 py-2 align-top">
      <div className="text-xs text-gray-900 dark:text-white whitespace-nowrap">
        Buy <span className="font-semibold">{fmt(plan.limit)}</span>
      </div>
      <div className="text-xs whitespace-nowrap">
        <span className="text-red-500">SL {fmt(plan.stop)}</span>
        <span className="text-gray-400"> · </span>
        <span className="text-emerald-500">TP {fmt(plan.target)}</span>
      </div>
      <div className="text-[10px] text-gray-500">risk {plan.risk_pct}%</div>
      <span className={`inline-block mt-1 text-[10px] px-1.5 py-0.5 rounded ${STATUS_STYLES[plan.status] || ''}`}>{statusText(plan)}</span>
      <Link to={`/journal/stockfvg/signal/${plan.id}`} className="block mt-1 text-[11px] text-indigo-500 hover:underline">Journal →</Link>
    </td>
  );
};

const distanceStyle = (pct) => {
  if (pct === null || pct === undefined) return 'text-gray-400';
  return pct >= 0 ? 'text-emerald-500' : 'text-gray-500';
};

const SignalRow = ({ row }) => (
  <tr className="border-t border-gray-200 dark:border-gray-700/50 text-sm">
    <td className="px-3 py-2 align-top">
      <Link to={`/journal/stockfvg/signal/${(row.variants.A || row.variants.B)?.id}`} className="font-semibold text-gray-900 dark:text-white hover:text-indigo-500">{row.ticker}</Link>
      <div className="text-[10px] text-gray-500">{row.symbol}</div>
    </td>
    <td className="px-3 py-2 text-right align-top text-gray-900 dark:text-white">{fmt(row.signal_close)}</td>
    <td className="px-3 py-2 text-right align-top">
      <div className="text-gray-900 dark:text-white">{fmt(row.price)}</div>
      <div className={`text-[10px] ${distanceStyle(row.to_gap_pct)}`}>
        {row.to_gap_pct === null || row.to_gap_pct === undefined ? '' : `gap ${row.to_gap_pct > 0 ? '+' : ''}${row.to_gap_pct}%`}
      </div>
    </td>
    <td className="px-3 py-2 text-right align-top text-gray-500 whitespace-nowrap">{fmt(row.gap_low)} – {fmt(row.gap_high)}</td>
    <td className="px-3 py-2 text-right align-top text-gray-900 dark:text-white">{Number(row.gap_atr).toFixed(2)}</td>
    <PlanCell plan={row.variants.A} />
    <PlanCell plan={row.variants.B} />
  </tr>
);

const SignalTable = ({ rows }) => (
  <div className="overflow-x-auto bg-white dark:bg-gray-800/60 border border-gray-200 dark:border-gray-700 rounded-lg">
    <table className="w-full">
      <thead>
        <tr className="text-left text-xs uppercase text-gray-500">
          <th className="px-3 py-2">Stock</th>
          <th className="px-3 py-2 text-right">Signal close</th>
          <th className="px-3 py-2 text-right">Price now</th>
          <th className="px-3 py-2 text-right">Gap</th>
          <th className="px-3 py-2 text-right">Gap / ATR</th>
          <th className="px-3 py-2">Bot A (2.5% / 5%)</th>
          <th className="px-3 py-2">Bot B (ATR / 3R)</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => <SignalRow key={r.ticker} row={r} />)}
      </tbody>
    </table>
  </div>
);

const EmptyState = () => (
  <div className="bg-white dark:bg-gray-800/30 border border-gray-200 dark:border-gray-700 rounded-lg p-12 text-center">
    <p className="text-gray-500 dark:text-gray-400">No signals yet — the engine scans Mon–Fri at 21:25 UTC, after the US close.</p>
  </div>
);

const StockFvgSignals = () => {
  const [data, setData] = useState(null);
  const [day, setDay] = useState('');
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

  useEffect(() => {
    refresh();
    const interval = setInterval(() => { if (!document.hidden) refresh(); }, 60000);
    return () => clearInterval(interval);
  }, [refresh]);

  const rows = data?.signals || [];
  const dates = data?.dates || [];

  return (
    <div className="min-h-screen bg-gray-50 dark:bg-gradient-to-br dark:from-gray-900 dark:via-gray-800 dark:to-gray-900 px-4 py-4 sm:p-6">
      <div className="max-w-7xl mx-auto">
        <div className="flex items-center justify-between mb-6 gap-3 flex-wrap">
          <div className="flex items-center gap-3">
            <div className="p-3 bg-indigo-100 dark:bg-indigo-500/20 rounded-lg border border-indigo-300 dark:border-indigo-500/50">
              <Signal className="w-7 h-7 text-indigo-500 dark:text-indigo-400" />
            </div>
            <div>
              <h1 className="text-xl sm:text-3xl font-bold text-gray-900 dark:text-white">Stock FVG Signals (daily)</h1>
              <p className="text-gray-600 dark:text-gray-400 text-xs sm:text-base">
                {data?.date ? `${data.count} bullish gaps on ${data.date}` : 'Bullish fair value gaps'} · deepest gap first
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <select value={day || data?.date || ''} onChange={(e) => setDay(e.target.value)}
              className="bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 rounded-lg px-3 py-2 text-sm text-gray-900 dark:text-white">
              {dates.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
            <button onClick={refresh} disabled={loading} className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 rounded-lg text-sm font-medium disabled:opacity-50">
              <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        {error && <div className="bg-red-500/10 border border-red-500/30 rounded-lg p-3 text-red-500 text-sm mb-4">{error}</div>}
        <MarketBanner ok={data?.market_ok} count={rows.length} />
        {rows.length === 0 ? <EmptyState /> : <SignalTable rows={rows} />}
        <p className="text-xs text-gray-500 mt-3">
          A signal is a daily candle whose low sits above the high two days earlier (gap ≥ 0.25 ATR) while the stock and SPY trade above their 200-day averages.
          Each bot rests a buy limit in the gap; &ldquo;gap&rdquo; under the live price shows how far the price must fall to reach the gap bottom.
        </p>
      </div>
    </div>
  );
};

export default StockFvgSignals;
