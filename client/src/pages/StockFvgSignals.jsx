import React, { useEffect, useCallback, useRef, useState } from 'react';
import axios from 'axios';
import { Signal, RefreshCw, ShieldAlert, ShieldCheck, ShieldOff, ScanSearch } from 'lucide-react';
import StockFvgSignalCard from '../components/signals/StockFvgSignalCard';
import api from '../services/api';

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

const EmptyState = ({ active }) => (
  <div className="bg-white dark:bg-gray-800/30 border border-gray-200 dark:border-gray-700 rounded-lg p-12 text-center shadow-sm">
    <p className="text-gray-500 dark:text-gray-400">
      {active
        ? 'No active signals — every buy limit has filled or expired. New gaps are scanned after each US close (21:25 UTC).'
        : 'No signals on this day.'}
    </p>
  </div>
);

const subtitle = (data) => {
  if (!data) return 'Daily bullish fair value gaps';
  if (data.mode === 'active') return `${data.count} active · buy limits waiting for price to dip into the gap`;
  return `${data.count} bullish gaps on ${data.date} · deepest gap first`;
};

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

const SCAN_POLL_MS = 5000;

const placedText = (variants) => (variants || []).map((v) => `${v.variant}: ${v.placed} new`).join(' · ');

const scanResultText = (last) => {
  if (!last) return 'No scan recorded yet';
  const when = new Date(last.finished_at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  const r = last.result || {};
  if (r.error) return `Last scan failed ${when}: ${r.error}`;
  if (r.skipped === 'disabled') return `Last scan ${when}: both bots are disabled`;
  if (r.skipped) return `Last scan ${when}: nothing new`;
  return `Last scan ${when} · session ${(r.sessions || []).join(', ')} · ${r.stocks} stocks · ${placedText(r.variants)}`;
};

const scanErrorText = (err) => {
  const code = err.response?.status;
  if (code === 401) return 'Log in to start a scan.';
  if (code === 403) return 'Only admins can start a scan.';
  return err.response?.data?.detail || err.message;
};

const useManualScan = (onFinished) => {
  const [state, setState] = useState({ running: false, last: null });
  const [scanError, setScanError] = useState(null);
  const wasRunning = useRef(false);

  const applyState = useCallback((next) => {
    if (wasRunning.current && !next.running) onFinished();
    wasRunning.current = next.running;
    setState(next);
  }, [onFinished]);

  const loadState = useCallback(async () => {
    try {
      const res = await axios.get(`${baseURL}/stock-fvg/scan/`);
      applyState(res.data);
    } catch (err) {
      setScanError(err.message);
    }
  }, [applyState]);

  useEffect(() => { loadState(); }, [loadState]);

  useEffect(() => {
    if (!state.running) return undefined;
    const timer = setInterval(loadState, SCAN_POLL_MS);
    return () => clearInterval(timer);
  }, [state.running, loadState]);

  const start = useCallback(async () => {
    setScanError(null);
    try {
      const res = await api.post('/stock-fvg/scan/run/');
      applyState(res.data);
    } catch (err) {
      if (err.response?.status === 409) applyState(err.response.data);
      else setScanError(scanErrorText(err));
    }
  }, [applyState]);

  return { ...state, scanError, start };
};

const ScanStatus = ({ running, last, scanError }) => (
  <div className="text-xs mb-4 -mt-3">
    {running && <span className="text-indigo-500 dark:text-indigo-400">Scanning ~160 stocks — this takes 2–3 minutes…</span>}
    {!running && <span className="text-gray-500 dark:text-gray-400">{scanResultText(last)}</span>}
    {scanError && <span className="ml-2 text-red-500">{scanError}</span>}
  </div>
);

const StockFvgSignals = () => {
  const [day, setDay] = useState('');
  const { data, loading, error, refresh } = useSignals(day);
  const afterScan = useCallback(() => { setDay(''); refresh(); }, [refresh]);
  const scan = useManualScan(afterScan);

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
                {subtitle(data)}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <select value={day} onChange={(e) => setDay(e.target.value)} title="Active signals or one scan day's history"
              className="bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 rounded-lg px-3 py-2 text-sm text-gray-900 dark:text-white">
              <option value="">Active signals</option>
              {(data?.dates || []).map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
            <button onClick={scan.start} disabled={scan.running} title="Scan every stock for new gaps now"
              className="flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 rounded-lg text-sm font-medium disabled:opacity-50">
              <ScanSearch className={`w-4 h-4 ${scan.running ? 'animate-pulse' : ''}`} />
              <span className="hidden sm:inline">{scan.running ? 'Scanning…' : 'Scan now'}</span>
            </button>
            <button onClick={refresh} disabled={loading} className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 rounded-lg text-sm font-medium disabled:opacity-50">
              <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
              <span className="hidden sm:inline">Refresh</span>
            </button>
          </div>
        </div>

        <ScanStatus running={scan.running} last={scan.last} scanError={scan.scanError} />
        {error && <div className="bg-red-500/10 border border-red-500/30 rounded-lg p-3 text-red-500 text-sm mb-4">{error}</div>}
        <MarketBanner data={data} />

        {signals.length === 0 ? <EmptyState active={!day} /> : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
            {signals.map((s) => <StockFvgSignalCard key={`${s.ticker}-${s.signal_date}`} signal={s} />)}
          </div>
        )}
      </div>
    </div>
  );
};

export default StockFvgSignals;
