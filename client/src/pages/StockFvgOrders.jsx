import React, { useEffect, useCallback, useState } from 'react';
import axios from 'axios';
import { Link } from 'react-router-dom';
import { Signal, RefreshCw } from 'lucide-react';

const baseURL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';

const fmt = (v) => {
  const n = parseFloat(v);
  if (Number.isNaN(n)) return 'N/A';
  return n.toLocaleString(undefined, { maximumFractionDigits: n >= 1 ? 2 : 6 });
};

const STATUS_STYLES = {
  PENDING: 'bg-blue-500/20 text-blue-500',
  FILLED: 'bg-emerald-500/20 text-emerald-500',
  SKIPPED: 'bg-amber-500/20 text-amber-500',
  EXPIRED: 'bg-gray-400/20 text-gray-400',
};

const SKIP_LABELS = {
  market_filter: 'SPY below 200-day avg',
  ticker_busy: 'order or trade already open',
  slots_full: '5 positions already open',
  bad_stop: 'invalid stop',
};

const VARIANTS = ['', 'A', 'B'];
const STATUSES = ['', 'PENDING', 'FILLED', 'EXPIRED', 'SKIPPED'];

const FilterSelect = ({ value, onChange, options, label }) => (
  <select value={value} onChange={(e) => onChange(e.target.value)}
    className="bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 rounded-lg px-3 py-2 text-sm text-gray-900 dark:text-white">
    {options.map((o) => <option key={o} value={o}>{o || label}</option>)}
  </select>
);

const OrderRow = ({ order }) => (
  <tr className="border-t border-gray-200 dark:border-gray-700/50 text-sm">
    <td className="px-3 py-2 font-semibold"><Link to={`/journal/stockfvg/signal/${order.id}`} className="text-gray-900 dark:text-white hover:text-indigo-500">{order.ticker}</Link></td>
    <td className="px-3 py-2 text-gray-500">{order.variant}</td>
    <td className="px-3 py-2 text-gray-500">{order.signal_date}</td>
    <td className="px-3 py-2 text-right text-gray-900 dark:text-white">{fmt(order.limit_price)}</td>
    <td className="px-3 py-2 text-right text-gray-500">{fmt(order.gap_low)} – {fmt(order.gap_high)}</td>
    <td className="px-3 py-2 text-right text-gray-500">{Number(order.gap_atr).toFixed(2)}</td>
    <td className="px-3 py-2">
      <span className={`text-[10px] px-1.5 py-0.5 rounded ${STATUS_STYLES[order.status] || ''}`}>{order.status}</span>
    </td>
    <td className="px-3 py-2 text-xs text-gray-500">{SKIP_LABELS[order.skip_reason] || order.skip_reason}</td>
  </tr>
);

const StockFvgOrders = () => {
  const [orders, setOrders] = useState([]);
  const [variant, setVariant] = useState('');
  const [status, setStatus] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({ page_size: '100' });
    if (variant) params.set('variant', variant);
    if (status) params.set('status', status);
    try {
      const res = await axios.get(`${baseURL}/stock-fvg/orders/?${params.toString()}`);
      setOrders(res.data?.results || []);
    } catch (err) {
      setError(err.response?.data?.detail || err.message);
    } finally {
      setLoading(false);
    }
  }, [variant, status]);

  useEffect(() => {
    refresh();
    const interval = setInterval(() => { if (!document.hidden) refresh(); }, 60000);
    return () => clearInterval(interval);
  }, [refresh]);

  return (
    <div className="min-h-screen bg-gray-50 dark:bg-gradient-to-br dark:from-gray-900 dark:via-gray-800 dark:to-gray-900 px-4 py-4 sm:p-6">
      <div className="max-w-7xl mx-auto">
        <div className="flex items-center justify-between mb-6 gap-3 flex-wrap">
          <div className="flex items-center gap-3">
            <div className="p-3 bg-indigo-100 dark:bg-indigo-500/20 rounded-lg border border-indigo-300 dark:border-indigo-500/50">
              <Signal className="w-7 h-7 text-indigo-500 dark:text-indigo-400" />
            </div>
            <div>
              <h1 className="text-xl sm:text-3xl font-bold text-gray-900 dark:text-white">Stock FVG Orders (daily)</h1>
              <p className="text-gray-600 dark:text-gray-400 text-xs sm:text-base">Buy limits placed on bullish fair value gaps · deepest gap first</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <FilterSelect value={variant} onChange={setVariant} options={VARIANTS} label="All variants" />
            <FilterSelect value={status} onChange={setStatus} options={STATUSES} label="All statuses" />
            <button onClick={refresh} disabled={loading} className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 rounded-lg text-sm font-medium disabled:opacity-50">
              <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        {error && <div className="bg-red-500/10 border border-red-500/30 rounded-lg p-3 text-red-500 text-sm mb-4">{error}</div>}

        {orders.length === 0 ? (
          <div className="bg-white dark:bg-gray-800/30 border border-gray-200 dark:border-gray-700 rounded-lg p-12 text-center">
            <p className="text-gray-500 dark:text-gray-400">No orders yet — the engine scans once a day after the US close.</p>
          </div>
        ) : (
          <div className="overflow-x-auto bg-white dark:bg-gray-800/60 border border-gray-200 dark:border-gray-700 rounded-lg">
            <table className="w-full">
              <thead>
                <tr className="text-left text-xs uppercase text-gray-500">
                  <th className="px-3 py-2">Stock</th>
                  <th className="px-3 py-2">Variant</th>
                  <th className="px-3 py-2">Signal day</th>
                  <th className="px-3 py-2 text-right">Limit</th>
                  <th className="px-3 py-2 text-right">Gap</th>
                  <th className="px-3 py-2 text-right">Gap / ATR</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Note</th>
                </tr>
              </thead>
              <tbody>
                {orders.map((o) => <OrderRow key={o.id} order={o} />)}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};

export default StockFvgOrders;
