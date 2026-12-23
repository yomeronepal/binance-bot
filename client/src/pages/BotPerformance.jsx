import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Bot, TrendingUp, TrendingDown, Target, BarChart3, Clock, DollarSign, Percent, Activity, X, Calendar, Zap, RefreshCw, FileBarChart, LineChart, CirclePlay, Download, ChevronDown, FileText, FileSpreadsheet, FileJson, Shield, ShieldOff, Search, BookOpen, FlaskConical } from 'lucide-react';
import TradeReport from '../components/common/TradeReport';
import TradeCharts from '../components/common/TradeCharts';
import BacktestReport from '../components/common/BacktestReport';
import ScanHealthBanner from '../components/common/ScanHealthBanner';
import MarketRegimePanel from '../components/common/MarketRegimePanel';
import AssetClassBadge from '../components/common/AssetClassBadge';
import { lazy, Suspense } from 'react';
const LazyTradeReplay = lazy(() => import('../components/common/TradeReplay'));

const SafeTradeReplay = ({ tradeId, onClose }) => (
  <Suspense fallback={
    <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center">
      <div className="bg-gray-900 rounded-xl p-8 text-gray-300">Loading chart...</div>
    </div>
  }>
    <LazyTradeReplay tradeId={tradeId} onClose={onClose} />
  </Suspense>
);
import axios from 'axios';
import { useAuthStore } from '../store/useAuthStore';
import api from '../services/api';
import PullToRefresh from '../components/common/PullToRefresh';

export const DEFAULT_BOT_SOURCE = {
  title: 'Bot Performance',
  subtitle: 'Live tracking of all signals with automated paper trading',
  summaryUrl: '/public/paper-trading/summary/',
  positionsUrl: '/public/paper-trading/open-positions/',
  listUrl: '/public/paper-trading/',
  exportUrl: '/public/paper-trading/export/',
  reportUrl: '/public/paper-trading/report/',
  closeUrl: (id) => `/public/paper-trading/${id}/close/`,
  storagePrefix: 'bot_perf_',
  features: { filters: true, windowFilters: true, export: true, report: true, graphs: true, replay: true },
};

const BotPerformance = ({ source = DEFAULT_BOT_SOURCE }) => {
  const feat = source.features || {};
  const sk = source.storagePrefix || 'bot_perf_';
  const navigate = useNavigate();
  const openJournal = source.journalBot ? (tradeId) => navigate(`/journal/${source.journalBot}/trade/${tradeId}`) : undefined;
  const { user } = useAuthStore();
  const isSuperUser = user?.is_superuser;
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [summary, setSummary] = useState(null);
  const [openPositions, setOpenPositions] = useState([]);
  const [recentTrades, setRecentTrades] = useState([]);
  const [activeTab, setActiveTab] = useState('overview');
  const [replayTradeId, setReplayTradeId] = useState(null);
  const [activeWindow, setActiveWindow] = useState(() => {
    return localStorage.getItem(`${sk}active_window`) || 'all';
  });
  const [direction, setDirection] = useState(() => {
    return localStorage.getItem(`${sk}direction`) || 'ALL';
  });
  const [minConfidence, setMinConfidence] = useState(() => localStorage.getItem(`${sk}min_confidence`) || 'ALL');
  const [weekday, setWeekday] = useState(() => {
    return localStorage.getItem(`${sk}weekday`) || 'ALL';
  });
  const [hour, setHour] = useState(() => {
    return localStorage.getItem(`${sk}hour`) || 'ALL';
  });
  const [month, setMonth] = useState(() => {
    return localStorage.getItem(`${sk}month`) || 'ALL';
  });
  const [year, setYear] = useState(() => {
    return localStorage.getItem(`${sk}year`) || 'ALL';
  });
  const [sessionWindow, setSessionWindow] = useState(() => {
    return localStorage.getItem(`${sk}session_window`) || 'all';
  });
  const [execution, setExecution] = useState(() => {
    return localStorage.getItem(`${sk}execution`) || 'all';
  });
  const [dtSessions, setDtSessions] = useState([]);
  const [symbolSearch, setSymbolSearch] = useState('');
  const [debouncedSymbol, setDebouncedSymbol] = useState('');
  const [totalTradesCount, setTotalTradesCount] = useState(0);
  const [exportOpen, setExportOpen] = useState(false);

  const buildExportUrl = (format) => {
    const baseURL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';
    const params = new URLSearchParams();
    params.append('fmt', format);
    if (feat.windowFilters) {
      if (activeWindow === 'gw1') params.append('golden_window', 'true');
      if (activeWindow === 'gw2') params.append('golden_window_2', 'true');
      if (activeWindow === 'outside_gw') params.append('outside_golden_window', 'true');
      if (activeWindow === 'gw1_ai') params.append('gw1_ai', 'true');
      if (activeWindow === 'gw2_ai') params.append('gw2_ai', 'true');
      if (activeWindow === 'top') params.append('top_performer', 'true');
      if (activeWindow === 'macro_allow') params.append('macro_filter', 'allow');
      if (activeWindow === 'macro_block') params.append('macro_filter', 'block');
      if (activeWindow === 'priority') params.append('priority', 'true');
    }
    if (direction !== 'ALL') params.append('direction', direction);
    if (minConfidence !== 'ALL') params.append('min_confidence', minConfidence);
    if (weekday !== 'ALL') params.append('weekday', weekday);
    if (hour !== 'ALL') params.append('hour', hour);
    if (month !== 'ALL') params.append('month', month);
    if (year !== 'ALL') params.append('year', year);
    if (execution !== 'all') params.append('execution', execution);
    return `${baseURL}${source.exportUrl}?${params.toString()}`;
  };

  const handleExport = (format) => {
    setExportOpen(false);
    window.open(buildExportUrl(format), '_blank');
  };

  useEffect(() => {
    if (!exportOpen) return;
    const handler = (e) => {
      if (!e.target.closest('[data-export-menu]')) setExportOpen(false);
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, [exportOpen]);

  useEffect(() => {
    localStorage.setItem(`${sk}active_window`, activeWindow);
  }, [activeWindow]);

  useEffect(() => {
    localStorage.setItem(`${sk}direction`, direction);
  }, [direction]);

  useEffect(() => {
    localStorage.setItem(`${sk}min_confidence`, minConfidence);
  }, [minConfidence]);

  useEffect(() => {
    localStorage.setItem(`${sk}weekday`, weekday);
  }, [weekday]);

  useEffect(() => {
    localStorage.setItem(`${sk}hour`, hour);
  }, [hour]);

  useEffect(() => {
    localStorage.setItem(`${sk}month`, month);
  }, [month]);

  useEffect(() => {
    localStorage.setItem(`${sk}year`, year);
  }, [year]);

  useEffect(() => {
    localStorage.setItem(`${sk}session_window`, sessionWindow);
  }, [sessionWindow]);

  useEffect(() => {
    localStorage.setItem(`${sk}execution`, execution);
  }, [execution]);

  useEffect(() => {
    if (!feat.sessionWindows || !source.sessionsUrl) return;
    const baseURL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';
    axios.get(`${baseURL}${source.sessionsUrl}`)
      .then((res) => setDtSessions(res.data.sessions || []))
      .catch(() => setDtSessions([]));
  }, []);

  const [currentPage, setCurrentPage] = useState(1);
  const [tradesPerPage] = useState(20);
  const [positionsPerPage] = useState(12);

  useEffect(() => {
    setCurrentPage(1);
  }, [activeTab]);

  useEffect(() => {
    const handle = setTimeout(() => {
      setDebouncedSymbol(symbolSearch.trim());
      setCurrentPage(1);
    }, 400);
    return () => clearTimeout(handle);
  }, [symbolSearch]);

  const handleCloseTrade = async (tradeId) => {
    if (!window.confirm('ADMIN ACTION: Are you sure you want to CLOSE this trade immediately at market price?')) return;

    try {
      await api.post(source.closeUrl(tradeId));
      alert('Trade closed successfully by Admin.');
      fetchPerformanceData();
      fetchTradeHistory();
    } catch (err) {
      console.error(err);
      alert('Failed to close trade: ' + (err.response?.data?.detail || err.message));
    }
  };



  const fetchPerformanceData = async () => {
    try {
      if (!summary) setLoading(true);
      const baseURL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';

      const params = new URLSearchParams();
      if (feat.windowFilters) {
        if (activeWindow === 'gw1') params.append('golden_window', 'true');
        if (activeWindow === 'gw2') params.append('golden_window_2', 'true');
        if (activeWindow === 'outside_gw') params.append('outside_golden_window', 'true');
        if (activeWindow === 'gw1_ai') params.append('gw1_ai', 'true');
        if (activeWindow === 'gw2_ai') params.append('gw2_ai', 'true');
        if (activeWindow === 'top') params.append('top_performer', 'true');
        if (activeWindow === 'macro_allow') params.append('macro_filter', 'allow');
        if (activeWindow === 'macro_block') params.append('macro_filter', 'block');
        if (activeWindow === 'priority') params.append('priority', 'true');
      }
      if (direction !== 'ALL') params.append('direction', direction);
      if (minConfidence !== 'ALL') params.append('min_confidence', minConfidence);
      if (weekday !== 'ALL') params.append('weekday', weekday);
      if (hour !== 'ALL') params.append('hour', hour);
      if (month !== 'ALL') params.append('month', month);
      if (year !== 'ALL') params.append('year', year);
      if (feat.sessionWindows && sessionWindow === 'priority') params.append('priority', 'true');
      else if (feat.sessionWindows && sessionWindow !== 'all') params.append('window', sessionWindow);
      if (execution !== 'all') params.append('execution', execution);

      const queryParams = params.toString() ? `?${params.toString()}` : '';

      const [summaryRes, positionsRes] = await Promise.all([
        axios.get(`${baseURL}${source.summaryUrl}${queryParams}`),
        axios.get(`${baseURL}${source.positionsUrl}${queryParams}`)
      ]);

      const positionsData = positionsRes.data;
      setOpenPositions(positionsData.positions || []);

      if (summaryRes.data && positionsData) {
        const liveUnrealizedPnl = positionsData.total_unrealized_pnl || 0;
        const performanceData = summaryRes.data.performance || {};

        setSummary({
          ...summaryRes.data,
          performance: {
            ...performanceData,
            unrealized_pnl: liveUnrealizedPnl,
            total_pnl: (performanceData.total_profit_loss || 0) + liveUnrealizedPnl,
          },
          total_investment: positionsData.total_investment || 0,
          total_current_value: positionsData.total_current_value || 0,
          total_unrealized_pnl: liveUnrealizedPnl,
        });
      } else {
        setSummary(summaryRes.data);
      }
      setError(null);
    } catch (err) {
      console.error('Error fetching performance:', err);
      if (!summary) setError(err.message);
    } finally {
      if (!summary) setLoading(false);
    }
  };

  const fetchTradeHistory = async () => {
    try {
      const baseURL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';
      const params = new URLSearchParams();
      params.append('page', currentPage);
      if (feat.windowFilters) {
        if (activeWindow === 'gw1') params.append('golden_window', 'true');
        if (activeWindow === 'gw2') params.append('golden_window_2', 'true');
        if (activeWindow === 'outside_gw') params.append('outside_golden_window', 'true');
        if (activeWindow === 'gw1_ai') params.append('gw1_ai', 'true');
        if (activeWindow === 'gw2_ai') params.append('gw2_ai', 'true');
        if (activeWindow === 'top') params.append('top_performer', 'true');
        if (activeWindow === 'macro_allow') params.append('macro_filter', 'allow');
        if (activeWindow === 'macro_block') params.append('macro_filter', 'block');
        if (activeWindow === 'priority') params.append('priority', 'true');
      }
      if (direction !== 'ALL') params.append('direction', direction);
      if (minConfidence !== 'ALL') params.append('min_confidence', minConfidence);
      if (weekday !== 'ALL') params.append('weekday', weekday);
      if (hour !== 'ALL') params.append('hour', hour);
      if (month !== 'ALL') params.append('month', month);
      if (year !== 'ALL') params.append('year', year);
      if (feat.sessionWindows && sessionWindow === 'priority') params.append('priority', 'true');
      else if (feat.sessionWindows && sessionWindow !== 'all') params.append('window', sessionWindow);
      if (execution !== 'all') params.append('execution', execution);
      if (debouncedSymbol) params.append('symbol', debouncedSymbol);

      const res = await axios.get(`${baseURL}${source.listUrl}?${params.toString()}`);

      if (res.data.results) {
        setRecentTrades(res.data.results);
        setTotalTradesCount(res.data.count);
      } else {
        setRecentTrades(res.data.trades || []);
        setTotalTradesCount(res.data.count || 0);
      }
    } catch (err) {
      console.error('Error fetching trades:', err);
    }
  };



  useEffect(() => {
    fetchPerformanceData();
  }, [activeWindow, direction, minConfidence, weekday, hour, month, year, sessionWindow, execution]);

  useEffect(() => {
    fetchTradeHistory();
  }, [activeWindow, direction, minConfidence, weekday, hour, month, year, sessionWindow, execution, debouncedSymbol, currentPage]);

  if (loading && !summary) {
    return (
      <div className="min-h-screen bg-gray-50 dark:bg-gradient-to-br dark:from-gray-900 dark:via-gray-800 dark:to-gray-900 flex items-center justify-center">
        <div className="text-center">
          <Activity className="w-12 h-12 text-blue-500 dark:text-blue-400 animate-pulse mx-auto mb-4" />
          <p className="text-gray-600 dark:text-gray-400">Loading bot performance...</p>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="min-h-screen bg-gray-50 dark:bg-gradient-to-br dark:from-gray-900 dark:via-gray-800 dark:to-gray-900 p-6">
        <div className="max-w-7xl mx-auto">
          <div className="bg-red-50 dark:bg-red-500/10 border border-red-200 dark:border-red-500/30 rounded-lg p-8 text-center">
            <p className="text-red-600 dark:text-red-400">Failed to load bot performance: {error}</p>
          </div>
        </div>
      </div>
    );
  }

  const botTotalPnl = parseFloat(summary?.bot_total_pnl || summary?.performance?.total_pnl || 0);
  const botWinRate = parseFloat(summary?.bot_win_rate || summary?.performance?.win_rate || 0);
  const botTotalTrades = parseInt(summary?.bot_total_trades || summary?.performance?.total_trades || 0);
  const botRealizedPnl = parseFloat(summary?.bot_realized_pnl || summary?.performance?.total_profit_loss || 0);
  const botUnrealizedPnl = parseFloat(summary?.bot_unrealized_pnl || summary?.total_unrealized_pnl || 0);
  const avgDuration = parseFloat(summary?.performance?.avg_duration_hours || 0);

  const performance = summary?.performance || {};
  const realizedPnl = botRealizedPnl;
  const unrealizedPnl = botUnrealizedPnl;
  const totalPnl = botTotalPnl;
  const winRate = botWinRate;
  const totalTrades = botTotalTrades;
  const openTradesCount = parseInt(summary?.open_trades_count || 0);
  const totalInvestment = parseFloat(summary?.total_investment || 0);
  const totalCurrentValue = parseFloat(summary?.total_current_value || 0);

  const stats = [
    {
      label: 'Total P/L (Live)',
      value: `${totalPnl >= 0 ? '+' : ''}$${Math.abs(totalPnl).toFixed(2)}`,
      subtext: `Realized: $${realizedPnl.toFixed(2)} | Unrealized: $${unrealizedPnl.toFixed(2)}`,
      icon: DollarSign,
      color: totalPnl >= 0 ? 'text-green-400' : 'text-red-400',
      bgGradient: totalPnl >= 0 ? 'from-green-500/20 to-green-600/10' : 'from-red-500/20 to-red-600/10',
      isLive: true,
    },
    {
      label: 'Win Rate',
      value: `${winRate.toFixed(1)}%`,
      subtext: `${performance.profitable_trades || 0}W / ${performance.losing_trades || 0}L`,
      icon: Target,
      color: winRate >= 50 ? 'text-green-400' : 'text-red-400',
      bgGradient: 'from-blue-500/20 to-purple-600/10',
    },
    {
      label: 'Portfolio Value (Live)',
      value: `$${totalCurrentValue.toFixed(2)}`,
      subtext: `Investment: $${totalInvestment.toFixed(2)} | ${openTradesCount} positions`,
      icon: Activity,
      color: totalCurrentValue >= totalInvestment ? 'text-green-400' : 'text-red-400',
      bgGradient: 'from-blue-500/20 to-cyan-600/10',
      isLive: true,
    },
    {
      label: 'Unrealized P/L (Live)',
      value: `${unrealizedPnl >= 0 ? '+' : ''}$${Math.abs(unrealizedPnl).toFixed(2)}`,
      subtext: `From ${openTradesCount} open positions`,
      icon: TrendingUp,
      color: unrealizedPnl >= 0 ? 'text-green-400' : 'text-red-400',
      bgGradient: unrealizedPnl >= 0 ? 'from-green-500/20 to-emerald-600/10' : 'from-red-500/20 to-orange-600/10',
      isLive: true,
    },
    {
      label: 'Realized P/L',
      value: `${realizedPnl >= 0 ? '+' : ''}$${Math.abs(realizedPnl).toFixed(2)}`,
      subtext: `From closed trades`,
      icon: TrendingDown,
      color: realizedPnl >= 0 ? 'text-green-400' : 'text-red-400',
      bgGradient: 'from-purple-500/20 to-pink-600/10',
    },
    {
      label: 'Total Signals',
      value: totalTrades,
      subtext: 'Tracked automatically',
      icon: BarChart3,
      color: 'text-purple-400',
      bgGradient: 'from-purple-500/20 to-pink-600/10',
    },
    {
      label: 'Avg Duration',
      value: `${avgDuration.toFixed(1)}h`,
      subtext: 'Average trade holding time',
      icon: Clock,
      color: 'text-indigo-400',
      bgGradient: 'from-indigo-500/20 to-blue-600/10',
    },
    {
      label: 'Max Drawdown',
      value: (() => {
        const drawdown = parseFloat(summary?.performance?.max_drawdown || 0);
        const totalPnl = parseFloat(summary?.performance?.total_profit_loss || 0);
        const initialCapital = 10000;

        const peakCapital = initialCapital + Math.max(0, totalPnl);

        const drawdownPct = peakCapital > 0 ? (drawdown / peakCapital * 100) : 0;

        return drawdownPct > 0 ? `-${drawdownPct.toFixed(2)}%` : '0.00%';
      })(),
      subtext: 'Peak to trough decline',
      icon: TrendingDown,
      color: 'text-red-400',
      bgGradient: 'from-red-500/20 to-orange-600/10',
    },
  ];

  const handleRefresh = async () => {
    await Promise.all([
      fetchPerformanceData(),
      fetchTradeHistory()
    ]);
  };

  return (
    <PullToRefresh onRefresh={handleRefresh}>
    <div className="min-h-screen bg-gray-50 dark:bg-gradient-to-br dark:from-gray-900 dark:via-gray-800 dark:to-gray-900 px-4 py-4 sm:p-6">
      <div className="max-w-7xl mx-auto">
        <div className="mb-8">
          {source.scanHealthUrl && <ScanHealthBanner url={source.scanHealthUrl} />}
          <div className="flex items-center gap-3 mb-4">
            <div className="p-3 bg-gradient-to-br from-blue-100 to-purple-100 dark:from-blue-500/20 dark:to-purple-500/20 rounded-lg border border-blue-300 dark:border-blue-500/50">
              <Bot className="w-8 h-8 text-blue-500 dark:text-blue-400" />
            </div>
            <div>
              <h1 className="text-xl sm:text-3xl font-bold text-gray-900 dark:text-white">{source.title}</h1>
              <p className="text-gray-600 dark:text-gray-400 text-xs sm:text-base">{source.subtitle}</p>
            </div>
            {summary?.live_trading_enabled !== undefined && (
              <span
                title={summary.binance_live_active
                  ? 'Placing real Binance futures orders'
                  : summary.live_trading_halted
                    ? 'Paused by the consecutive-SL circuit breaker until a take-profit'
                    : 'Live futures execution is disabled'}
                className={`ml-auto flex-shrink-0 inline-flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-semibold ${
                  summary.binance_live_active
                    ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400'
                    : summary.live_trading_halted
                      ? 'bg-amber-500/15 text-amber-600 dark:text-amber-400'
                      : 'bg-gray-400/15 text-gray-500 dark:text-gray-400'
                }`}
              >
                <span className={`w-2 h-2 rounded-full ${
                  summary.binance_live_active
                    ? 'bg-emerald-500 animate-pulse'
                    : summary.live_trading_halted ? 'bg-amber-500' : 'bg-gray-400'
                }`} />
                Binance Live: {summary.binance_live_active
                  ? 'ON'
                  : summary.live_trading_halted ? 'OFF · Halted (SL streak)' : 'OFF'}
              </span>
            )}
          </div>

          <div className="bg-gradient-to-r from-blue-50 to-purple-50 dark:from-blue-500/10 dark:to-purple-500/10 border border-blue-200 dark:border-blue-500/30 rounded-lg p-3 sm:p-4">
            <div className="flex items-start sm:items-center justify-between gap-2">
              <p className="text-blue-600 dark:text-blue-300 text-xs sm:text-sm flex items-center flex-wrap gap-1">
                <Activity className="w-3.5 h-3.5 sm:w-4 sm:h-4 animate-pulse flex-shrink-0" />
                <span>Auto paper trading $100 per signal</span>
                <span className="px-1.5 py-0.5 bg-green-100 dark:bg-green-500/20 border border-green-300 dark:border-green-500/50 rounded text-[10px] sm:text-xs text-green-600 dark:text-green-400 flex items-center gap-1">
                  <span className="w-1.5 h-1.5 bg-green-500 rounded-full animate-pulse"></span>
                  LIVE
                </span>
              </p>
            </div>
          </div>


          {feat.filters && (
          <div className="mt-6 mb-6 space-y-4">
            {feat.sessionWindows && (
            <div className="flex flex-col gap-2 bg-white dark:bg-gray-800 rounded-xl p-2 shadow-sm border border-gray-100 dark:border-gray-700">
              <div className="flex items-center gap-2 overflow-x-auto no-scrollbar w-full p-1">
                {[
                  { val: 'all', label: 'All Trades', color: 'blue' },
                  { val: 'ai', label: 'In AI Window', color: 'cyan' },
                  { val: 'priority', label: 'Priority', color: 'rose' },
                  { val: 'outside', label: 'Outside Window', color: 'gray' },
                ].map((w) => (
                  <button
                    key={w.val}
                    onClick={() => setSessionWindow(w.val)}
                    className={`flex-shrink-0 px-3 sm:px-4 py-2 text-xs sm:text-sm font-medium rounded-lg transition-all ${sessionWindow === w.val
                      ? `bg-${w.color}-600 text-white shadow-md`
                      : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50'
                      }`}
                  >
                    {w.label}
                  </button>
                ))}
              </div>
              <div className="px-2 pb-1 text-[10px] text-gray-500 dark:text-gray-400">
                {dtSessions.length === 0
                  ? 'No optimized windows yet — the session optimizer needs more closed paper trades.'
                  : `AI windows (NPT): ${dtSessions.map((s) => `${String(s.start_hour).padStart(2, '0')}:00–${String(s.end_hour).padStart(2, '0')}:00${s.active_days && s.active_days.length ? ` [days ${s.active_days.join(',')}]` : ''}`).join('  ·  ')}`}
              </div>
            </div>
            )}
            {feat.windowFilters && <MarketRegimePanel />}

            <div className="flex flex-col md:flex-row items-stretch md:items-center justify-between gap-2 bg-white dark:bg-gray-800 rounded-xl p-2 shadow-sm border border-gray-100 dark:border-gray-700">

              {feat.windowFilters && (
              <div className="flex items-center gap-1.5 sm:gap-2 overflow-x-auto w-full md:w-auto p-1 no-scrollbar">
                <button
                  onClick={() => setActiveWindow('all')}
                  className={`flex-shrink-0 px-2.5 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm font-medium rounded-lg transition-all ${activeWindow === 'all'
                    ? 'bg-blue-600 text-white shadow-md shadow-blue-500/20'
                    : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50'
                    }`}
                >
                  All Trades
                </button>

                <button
                  onClick={() => setActiveWindow('gw1')}
                  className={`flex-shrink-0 px-2.5 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm font-medium rounded-lg transition-all flex items-center gap-2 ${activeWindow === 'gw1'
                    ? 'bg-amber-500 text-white shadow-md shadow-amber-500/20'
                    : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50'
                    }`}
                >
                  <Clock className="w-4 h-4" />
                  GW 1
                </button>

                <button
                  onClick={() => setActiveWindow('gw2')}
                  title="Sun, Wed, Thu (21:00-23:00 NPT)"
                  className={`flex-shrink-0 px-2.5 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm font-medium rounded-lg transition-all flex items-center gap-2 ${activeWindow === 'gw2'
                    ? 'bg-purple-600 text-white shadow-md shadow-purple-500/20'
                    : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50'
                    }`}
                >
                  <Clock className="w-4 h-4" />
                  GW 2
                </button>

                <button
                  onClick={() => setActiveWindow('outside_gw')}
                  className={`flex-shrink-0 px-2.5 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm font-medium rounded-lg transition-all flex items-center gap-2 ${activeWindow === 'outside_gw'
                    ? 'bg-gray-700 text-white shadow-md shadow-gray-500/20 dark:bg-gray-600'
                    : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50'
                    }`}
                >
                  <Clock className="w-4 h-4" />
                  Outside GW
                </button>

                <span className="text-gray-300 dark:text-gray-600">|</span>

                <button
                  onClick={() => setActiveWindow('gw1_ai')}
                  title="Auto-optimized GW1 windows (all days, >= 60% win rate)"
                  className={`flex-shrink-0 px-2.5 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm font-medium rounded-lg transition-all flex items-center gap-2 ${activeWindow === 'gw1_ai'
                    ? 'bg-cyan-600 text-white shadow-md shadow-cyan-500/20'
                    : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50'
                    }`}
                >
                  <Zap className="w-4 h-4" />
                  GW1 AI
                </button>

                <button
                  onClick={() => setActiveWindow('gw2_ai')}
                  title="Auto-optimized GW2 windows (specific days, >= 60% win rate)"
                  className={`flex-shrink-0 px-2.5 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm font-medium rounded-lg transition-all flex items-center gap-2 ${activeWindow === 'gw2_ai'
                    ? 'bg-indigo-600 text-white shadow-md shadow-indigo-500/20'
                    : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50'
                    }`}
                >
                  <Zap className="w-4 h-4" />
                  GW2 AI
                </button>

                <button
                  onClick={() => setActiveWindow('priority')}
                  title="Priority signals only"
                  className={`flex-shrink-0 px-2.5 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm font-medium rounded-lg transition-all flex items-center gap-2 ${activeWindow === 'priority'
                    ? 'bg-rose-600 text-white shadow-md shadow-rose-500/20'
                    : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50'
                    }`}
                >
                  <Zap className="w-4 h-4" />
                  Priority
                </button>

                <span className="text-gray-300 dark:text-gray-600">|</span>

                <button
                  onClick={() => setActiveWindow('top')}
                  title="Symbols in the latest top-10 performers snapshot"
                  className={`flex-shrink-0 px-2.5 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm font-medium rounded-lg transition-all flex items-center gap-2 ${activeWindow === 'top'
                    ? 'bg-amber-500 text-white shadow-md shadow-amber-500/20'
                    : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50'
                    }`}
                >
                  <Zap className="w-4 h-4" />
                  Top Performers
                </button>

                <button
                  onClick={() => setActiveWindow('macro_allow')}
                  title="Only signals the BTC macro filter would have allowed"
                  className={`flex-shrink-0 px-2.5 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm font-medium rounded-lg transition-all flex items-center gap-2 ${activeWindow === 'macro_allow'
                    ? 'bg-emerald-600 text-white shadow-md shadow-emerald-500/20'
                    : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50'
                    }`}
                >
                  <Shield className="w-4 h-4" />
                  Macro Allowed
                </button>

                <button
                  onClick={() => setActiveWindow('macro_block')}
                  title="Only signals the BTC macro filter would have blocked (analysis)"
                  className={`flex-shrink-0 px-2.5 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm font-medium rounded-lg transition-all flex items-center gap-2 ${activeWindow === 'macro_block'
                    ? 'bg-rose-600 text-white shadow-md shadow-rose-500/20'
                    : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50'
                    }`}
                >
                  <ShieldOff className="w-4 h-4" />
                  Macro Blocked
                </button>
              </div>
              )}

              <div className="flex items-center gap-2 w-full md:w-auto">
                {feat.export && (
                <div className="relative w-full md:w-auto" data-export-menu>
                  <button
                    type="button"
                    onClick={() => setExportOpen((v) => !v)}
                    title="Export the filtered trade history for offline analysis"
                    className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-emerald-600 dark:text-emerald-400 hover:bg-emerald-50 dark:hover:bg-emerald-900/20 rounded-lg transition-colors w-full md:w-auto justify-center"
                  >
                    <Download className="w-4 h-4" />
                    Export
                    <ChevronDown className={`w-3.5 h-3.5 transition-transform ${exportOpen ? 'rotate-180' : ''}`} />
                  </button>

                  {exportOpen && (
                    <div className="absolute right-0 mt-1 w-48 bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-lg shadow-lg z-20 overflow-hidden">
                      <button
                        onClick={() => handleExport('csv')}
                        className="flex items-center gap-2 w-full px-3 py-2 text-sm text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700/60 text-left"
                      >
                        <FileText className="w-4 h-4 text-gray-500" />
                        Export as CSV
                      </button>
                      <button
                        onClick={() => handleExport('xlsx')}
                        className="flex items-center gap-2 w-full px-3 py-2 text-sm text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700/60 text-left"
                      >
                        <FileSpreadsheet className="w-4 h-4 text-emerald-500" />
                        Export as Excel
                      </button>
                      <button
                        onClick={() => handleExport('json')}
                        className="flex items-center gap-2 w-full px-3 py-2 text-sm text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700/60 text-left"
                      >
                        <FileJson className="w-4 h-4 text-amber-500" />
                        Export as JSON
                      </button>
                      <div className="px-3 py-2 text-[10px] text-gray-500 dark:text-gray-400 border-t border-gray-100 dark:border-gray-700">
                        Uses current filters · max 50,000 rows
                      </div>
                    </div>
                  )}
                </div>
                )}

                <button
                  onClick={() => { fetchPerformanceData(); fetchTradeHistory(); }}
                  disabled={loading}
                  className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/20 rounded-lg transition-colors disabled:opacity-50 w-full md:w-auto justify-center"
                >
                  <Activity className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
                  {loading ? 'Refreshing...' : 'Refresh Data'}
                </button>
              </div>
            </div>

            <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-2 bg-white dark:bg-gray-800 rounded-xl p-2 shadow-sm border border-gray-100 dark:border-gray-700">
              <div className="flex items-center gap-2 overflow-x-auto no-scrollbar w-full p-1">
                {[
                  { val: 'ALL', label: 'All', color: 'blue' },
                  { val: 'LONG', label: 'LONG', color: 'green', icon: TrendingUp },
                  { val: 'SHORT', label: 'SHORT', color: 'red', icon: TrendingDown },
                ].map((d) => (
                  <button
                    key={d.val}
                    onClick={() => setDirection(d.val)}
                    className={`flex-shrink-0 px-3 sm:px-4 py-2 text-xs sm:text-sm font-medium rounded-lg transition-all flex items-center gap-1.5 ${direction === d.val
                      ? `bg-${d.color}-600 text-white shadow-md`
                      : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50'
                      }`}
                  >
                    {d.icon && <d.icon className="w-3.5 h-3.5" />}
                    {d.label}
                  </button>
                ))}
              </div>

              <div className="flex items-center gap-2 overflow-x-auto no-scrollbar w-full sm:w-auto p-1">
                {[
                  { val: 'all', label: 'All', active: 'bg-blue-600 text-white shadow-md' },
                  { val: 'taken', label: 'Taken', active: 'bg-green-600 text-white shadow-md' },
                  { val: 'skipped', label: 'Skipped', active: 'bg-amber-500 text-white shadow-md' },
                ].map((e) => (
                  <button
                    key={e.val}
                    onClick={() => setExecution(e.val)}
                    title="Which trades the live gates (2-loss daily breaker, losing-streak pause) took vs skipped"
                    className={`flex-shrink-0 px-3 sm:px-4 py-2 text-xs sm:text-sm font-medium rounded-lg transition-all ${execution === e.val
                      ? e.active
                      : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50'
                      }`}
                  >
                    {e.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
              <select
                value={minConfidence}
                onChange={(e) => setMinConfidence(e.target.value)}
                className="px-3 py-2 text-xs sm:text-sm font-medium rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500 transition-all"
              >
                <option value="ALL">Min conf: All</option>
                <option value="0.70">≥ 70%</option>
                <option value="0.75">≥ 75%</option>
                <option value="0.80">≥ 80%</option>
                <option value="0.85">≥ 85%</option>
              </select>

              <select
                value={weekday}
                onChange={(e) => setWeekday(e.target.value)}
                className="px-3 py-2 text-xs sm:text-sm font-medium rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500 transition-all"
              >
                <option value="ALL">All Days</option>
                {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((day, index) => (
                  <option key={day} value={String(index + 1)}>{day}</option>
                ))}
              </select>

              <select
                value={hour}
                onChange={(e) => setHour(e.target.value)}
                className="px-3 py-2 text-xs sm:text-sm font-medium rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500 transition-all"
              >
                <option value="ALL">All Hours</option>
                {Array.from({ length: 24 }, (_, i) => i).map((h) => (
                  <option key={h} value={String(h)}>{String(h).padStart(2, '0')}:00</option>
                ))}
              </select>

              <select
                value={month}
                onChange={(e) => setMonth(e.target.value)}
                className="px-3 py-2 text-xs sm:text-sm font-medium rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500 transition-all"
              >
                <option value="ALL">All Months</option>
                {['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'].map((m, index) => (
                  <option key={m} value={String(index + 1)}>{m}</option>
                ))}
              </select>

              <select
                value={year}
                onChange={(e) => setYear(e.target.value)}
                className="px-3 py-2 text-xs sm:text-sm font-medium rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500 transition-all"
              >
                <option value="ALL">All Years</option>
                {Array.from({ length: 5 }, (_, i) => new Date().getFullYear() - i).map((y) => (
                  <option key={y} value={String(y)}>{y}</option>
                ))}
              </select>
            </div>
          </div>
          )}
        </div>

        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3 sm:gap-4 mb-8">
          {stats.map((stat, index) => (
            <div key={index} className="relative overflow-hidden bg-white dark:bg-gray-800/30 backdrop-blur-sm border border-gray-200 dark:border-gray-700 rounded-lg p-3 sm:p-6 hover:border-gray-300 dark:hover:border-gray-600 transition-all group shadow-sm">
              <div className={`absolute inset-0 bg-gradient-to-br ${stat.bgGradient} opacity-0 group-hover:opacity-100 transition-opacity`} />
              <div className="relative">
                <div className="flex items-center justify-between mb-2">
                  <div className="flex items-center gap-1 sm:gap-2">
                    <span className="text-gray-600 dark:text-gray-400 text-xs sm:text-sm truncate">{stat.label}</span>
                    {stat.isLive && (
                      <span className="flex items-center gap-1 px-2 py-0.5 bg-green-100 dark:bg-green-500/20 border border-green-300 dark:border-green-500/50 rounded text-xs text-green-600 dark:text-green-400">
                        <span className="w-1.5 h-1.5 bg-green-500 dark:bg-green-400 rounded-full animate-pulse"></span>
                        LIVE
                      </span>
                    )}
                  </div>
                  <stat.icon className={`w-5 h-5 ${stat.color}`} />
                </div>
                <div className={`text-lg sm:text-2xl font-bold ${stat.color} mb-1 truncate`}>{stat.value}</div>
                <div className="text-xs sm:text-sm text-gray-500 truncate">{stat.subtext}</div>
              </div>
            </div>
          ))}
        </div>

        <div className="mb-6">
          <div className="flex overflow-x-auto no-scrollbar border-b border-gray-200 dark:border-gray-700">
            {[
              { key: 'overview', label: 'Overview' },
              { key: 'open', label: `Open (${openTradesCount})` },
              { key: 'history', label: 'History' },
              ...(feat.report ? [{ key: 'report', label: 'Report', icon: FileBarChart }] : []),
              ...(feat.graphs ? [{ key: 'graphs', label: 'Graphs', icon: LineChart }] : []),
              ...(source.backtestBot ? [{ key: 'backtest', label: 'Backtest', icon: FlaskConical }] : []),
            ].map((tab) => (
              <button
                key={tab.key}
                onClick={() => setActiveTab(tab.key)}
                className={`flex-shrink-0 px-4 sm:px-6 py-3 text-sm font-medium transition-all whitespace-nowrap flex items-center gap-1.5 ${activeTab === tab.key
                  ? 'text-blue-600 dark:text-blue-400 border-b-2 border-blue-600 dark:border-blue-400'
                  : 'text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-white'
                  }`}
              >
                {tab.icon && <tab.icon className="w-4 h-4" />}
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        {
          activeTab === 'overview' && (
            <div className="space-y-6">
              <div>
                <h2 className="text-xl font-bold text-gray-900 dark:text-white mb-4">Current Open Positions</h2>
                {openPositions.length > 0 ? (
                  <div className="grid gap-3 sm:gap-4 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3">
                    {openPositions.slice(0, 6).map((position) => (
                      <PositionCard
                        key={position.trade_id}
                        position={position}
                        isSuperUser={isSuperUser}
                        onClose={isSuperUser ? () => handleCloseTrade(position.trade_id) : null}
                        onOpen={openJournal ? () => openJournal(position.trade_id) : null}
                      />
                    ))}
                  </div>
                ) : (
                  <div className="bg-white dark:bg-gray-800/30 border border-gray-200 dark:border-gray-700 rounded-lg p-8 text-center shadow-sm">
                    <p className="text-gray-600 dark:text-gray-400">No open positions at the moment</p>
                  </div>
                )}
              </div>

              <div>
                <h2 className="text-xl font-bold text-gray-900 dark:text-white mb-4">Recent Closed Trades</h2>
                {recentTrades.length > 0 ? (
                  <div className="bg-white dark:bg-gray-800/30 border border-gray-200 dark:border-gray-700 rounded-lg overflow-hidden shadow-sm">
                    <TradeHistoryTable trades={recentTrades.slice(0, 10)} onReplay={feat.replay ? setReplayTradeId : undefined} onJournal={openJournal} />
                  </div>
                ) : (
                  <div className="bg-white dark:bg-gray-800/30 border border-gray-200 dark:border-gray-700 rounded-lg p-8 text-center shadow-sm">
                    <p className="text-gray-600 dark:text-gray-400">No closed trades yet</p>
                  </div>
                )}
              </div>
            </div>
          )
        }

        {
          activeTab === 'open' && (
            <div>
              {openPositions.length > 0 ? (
                <>
                  <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3 mb-4">
                    {openPositions
                      .slice(
                        (currentPage - 1) * positionsPerPage,
                        currentPage * positionsPerPage
                      )
                      .map((position) => (
                        <PositionCard
                          key={position.trade_id}
                          position={position}
                          isSuperUser={isSuperUser}
                          onClose={isSuperUser ? () => handleCloseTrade(position.trade_id) : null}
                          onOpen={openJournal ? () => openJournal(position.trade_id) : null}
                        />
                      ))}
                  </div>

                  {openPositions.length > positionsPerPage && (
                    <div className="flex flex-col sm:flex-row items-center justify-between gap-2 px-3 sm:px-4 py-2 sm:py-3 bg-white dark:bg-gray-800/30 border border-gray-200 dark:border-gray-700 rounded-lg shadow-sm">
                      <div className="text-xs sm:text-sm text-gray-600 dark:text-gray-400">
                        {((currentPage - 1) * positionsPerPage) + 1}-{Math.min(currentPage * positionsPerPage, openPositions.length)} of {openPositions.length}
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => setCurrentPage(prev => Math.max(1, prev - 1))}
                          disabled={currentPage === 1}
                          className="px-3 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm bg-gray-200 dark:bg-gray-700 text-gray-800 dark:text-white rounded hover:bg-gray-300 dark:hover:bg-gray-600 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                        >
                          Previous
                        </button>
                        <span className="text-gray-800 dark:text-white text-xs sm:text-sm px-2 sm:px-4">
                          {currentPage}/ {Math.ceil(openPositions.length / positionsPerPage)}
                        </span>
                        <button
                          onClick={() => setCurrentPage(prev => Math.min(Math.ceil(openPositions.length / positionsPerPage), prev + 1))}
                          disabled={currentPage >= Math.ceil(openPositions.length / positionsPerPage)}
                          className="px-3 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm bg-gray-200 dark:bg-gray-700 text-gray-800 dark:text-white rounded hover:bg-gray-300 dark:hover:bg-gray-600 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                        >
                          Next
                        </button>
                      </div>
                    </div>
                  )}
                </>
              ) : (
                <div className="bg-white dark:bg-gray-800/30 border border-gray-200 dark:border-gray-700 rounded-lg p-12 text-center shadow-sm">
                  <Activity className="w-16 h-16 text-gray-400 dark:text-gray-600 mx-auto mb-4" />
                  <p className="text-gray-600 dark:text-gray-400 text-lg">No open positions</p>
                </div>
              )}
            </div>
          )
        }

        {
          activeTab === 'history' && (
            <div>
              <div className="mb-4 relative w-full sm:max-w-xs">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400 pointer-events-none" />
                <input
                  type="text"
                  value={symbolSearch}
                  onChange={(e) => setSymbolSearch(e.target.value)}
                  placeholder="Search symbol (e.g. BTC)"
                  className="w-full pl-9 pr-8 py-2 text-sm rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
                {symbolSearch && (
                  <button
                    type="button"
                    onClick={() => setSymbolSearch('')}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600 dark:hover:text-gray-200"
                    aria-label="Clear search"
                  >
                    <X className="w-4 h-4" />
                  </button>
                )}
              </div>
              {recentTrades.length > 0 ? (
                <>
                  <div className="bg-white dark:bg-gray-800/30 border border-gray-200 dark:border-gray-700 rounded-lg overflow-hidden mb-4 shadow-sm">
                    <TradeHistoryTable
                      trades={recentTrades}
                      onReplay={feat.replay ? setReplayTradeId : undefined}
                      onJournal={openJournal}
                    />
                  </div>

                  {totalTradesCount > tradesPerPage && (
                    <div className="flex items-center justify-between px-4 py-3 bg-white dark:bg-gray-800/30 border border-gray-200 dark:border-gray-700 rounded-lg shadow-sm">
                      <div className="text-sm text-gray-600 dark:text-gray-400">
                        Showing {((currentPage - 1) * tradesPerPage) + 1} to {Math.min(currentPage * tradesPerPage, totalTradesCount)} of {totalTradesCount} trades
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => setCurrentPage(prev => Math.max(1, prev - 1))}
                          disabled={currentPage === 1}
                          className="px-3 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm bg-gray-200 dark:bg-gray-700 text-gray-800 dark:text-white rounded hover:bg-gray-300 dark:hover:bg-gray-600 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                        >
                          Previous
                        </button>
                        <span className="text-gray-800 dark:text-white text-xs sm:text-sm px-2 sm:px-4">
                          {currentPage}/ {Math.ceil(totalTradesCount / tradesPerPage)}
                        </span>
                        <button
                          onClick={() => setCurrentPage(prev => Math.min(Math.ceil(totalTradesCount / tradesPerPage), prev + 1))}
                          disabled={currentPage >= Math.ceil(totalTradesCount / tradesPerPage)}
                          className="px-3 sm:px-4 py-1.5 sm:py-2 text-xs sm:text-sm bg-gray-200 dark:bg-gray-700 text-gray-800 dark:text-white rounded hover:bg-gray-300 dark:hover:bg-gray-600 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                        >
                          Next
                        </button>
                      </div>
                    </div>
                  )}
                </>
              ) : (
                <div className="bg-white dark:bg-gray-800/30 border border-gray-200 dark:border-gray-700 rounded-lg p-12 text-center shadow-sm">
                  <BarChart3 className="w-16 h-16 text-gray-400 dark:text-gray-600 mx-auto mb-4" />
                  <p className="text-gray-600 dark:text-gray-400 text-lg">
                    {debouncedSymbol ? `No trades found for "${debouncedSymbol}"` : 'No trade history yet'}
                  </p>
                </div>
              )}
            </div>
          )
        }

        {activeTab === 'backtest' && source.backtestBot && (
          <BacktestReport bot={source.backtestBot} />
        )}

        {activeTab === 'report' && (
          <TradeReport
            apiUrl={source.reportUrl}
            filters={{
              golden_window: activeWindow === 'gw1' ? 'true' : undefined,
              golden_window_2: activeWindow === 'gw2' ? 'true' : undefined,
              outside_golden_window: activeWindow === 'outside_gw' ? 'true' : undefined,
              gw1_ai: activeWindow === 'gw1_ai' ? 'true' : undefined,
              gw2_ai: activeWindow === 'gw2_ai' ? 'true' : undefined,
              priority: (activeWindow === 'priority' || sessionWindow === 'priority') ? 'true' : undefined,
              window: feat.sessionWindows && sessionWindow !== 'priority' && sessionWindow !== 'all' ? sessionWindow : undefined,
              execution: execution !== 'all' ? execution : undefined,
              direction: direction,
              weekday: weekday,
              hour: hour,
              month: month,
              year: year,
            }}
          />
        )}

        {activeTab === 'graphs' && (
          <TradeCharts
            apiUrl={source.reportUrl}
            filters={{
              golden_window: activeWindow === 'gw1' ? 'true' : undefined,
              golden_window_2: activeWindow === 'gw2' ? 'true' : undefined,
              outside_golden_window: activeWindow === 'outside_gw' ? 'true' : undefined,
              gw1_ai: activeWindow === 'gw1_ai' ? 'true' : undefined,
              gw2_ai: activeWindow === 'gw2_ai' ? 'true' : undefined,
              priority: (activeWindow === 'priority' || sessionWindow === 'priority') ? 'true' : undefined,
              window: feat.sessionWindows && sessionWindow !== 'priority' && sessionWindow !== 'all' ? sessionWindow : undefined,
              execution: execution !== 'all' ? execution : undefined,
              direction: direction,
              weekday: weekday,
              hour: hour,
              month: month,
              year: year,
            }}
          />
        )}
      </div >
    </div >
    {replayTradeId && (
      <SafeTradeReplay tradeId={replayTradeId} onClose={() => setReplayTradeId(null)} />
    )}
    </PullToRefresh>
  );
};

const formatPrice = (price) => {
  const p = parseFloat(price);
  if (p === 0) return '$0';
  if (p >= 1000) return `$${p.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  if (p >= 1) return `$${p.toFixed(4)}`;
  if (p >= 0.01) return `$${p.toFixed(6)}`;
  return `$${p.toPrecision(4)}`;
};

const formatClock = (value, utc = false) => {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  const opts = { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' };
  if (utc) opts.timeZone = 'UTC';
  return date.toLocaleString([], opts);
};

const DualTime = ({ value, align = 'left' }) => {
  if (!value) return <span className="text-gray-400">—</span>;
  return (
    <div className={`leading-tight ${align === 'right' ? 'text-right' : ''}`}>
      <div className="text-gray-700 dark:text-gray-300">{formatClock(value)}</div>
      <div className="text-[10px] text-gray-400 dark:text-gray-500">{formatClock(value, true)} UTC</div>
    </div>
  );
};

/**
 * P/L in USDT if the position closes at a price level, before fees.
 * @param {object} position Open position with entry, quantity, direction.
 * @param {number|string} level Exit price.
 * @returns {number|null} Amount, or null when it cannot be computed.
 */
const levelPnl = (position, level) => {
  const qty = parseFloat(position.quantity);
  const entry = parseFloat(position.entry_price);
  const exit = parseFloat(level);
  if (!qty || !entry || !exit) return null;
  const side = position.direction === 'SHORT' ? -1 : 1;
  return side * (exit - entry) * qty;
};

/**
 * Signed dollar text such as "+$100.00" or "-$50.00".
 * @param {number} amount Amount in USDT.
 * @returns {string} Formatted amount.
 */
const signedUsd = (amount) => `${amount >= 0 ? '+' : '-'}$${Math.abs(amount).toFixed(2)}`;

/**
 * Unrealized P/L percent on margin, from whichever field the bot sends.
 * @param {object} position Open position.
 * @returns {number} Percent.
 */
const pnlPercent = (position) => parseFloat(
  position.unrealized_pnl_pct ?? position.profit_loss_percentage ?? 0,
);

/**
 * Price level with the P/L the position would make there.
 * @param {object} props
 * @param {string} props.label Level name.
 * @param {object} props.position Open position.
 * @param {number|string} props.level Exit price.
 * @param {string} props.tone Tailwind text colour classes.
 * @returns {JSX.Element}
 */
const LevelCell = ({ label, position, level, tone }) => {
  const amount = levelPnl(position, level);
  return (
    <div>
      <span className="text-gray-500 dark:text-gray-500">{label}</span>
      <div className={`${tone} font-mono text-xs`}>
        {formatPrice(level)}
        {amount != null && (
          <span className="ml-1 text-[10px] font-semibold">{signedUsd(amount)}</span>
        )}
      </div>
    </div>
  );
};

const PositionCard = ({ position, isSuperUser, onClose, onOpen }) => {
  const pnl = parseFloat(position.unrealized_pnl || 0);
  const pnlPct = pnlPercent(position);
  const priceChangePct = parseFloat(position.price_change_pct || 0);
  const hasLivePrice = position.has_real_time_price;

  return (
    <div onClick={onOpen || undefined} title={onOpen ? 'Open trade journal' : undefined}
      className={`bg-white dark:bg-gray-800/50 border border-gray-200 dark:border-gray-700 rounded-lg overflow-hidden hover:border-blue-400 dark:hover:border-blue-500/50 transition-all shadow-sm relative group ${onOpen ? 'cursor-pointer' : ''}`}>
      <div className={`h-1 ${pnl >= 0 ? 'bg-green-500' : 'bg-red-500'}`} />

      {isSuperUser && onClose && (
        <button
          onClick={(e) => { e.stopPropagation(); onClose(); }}
          className="absolute top-3 right-2 p-1 bg-red-100 dark:bg-red-500/20 text-red-600 dark:text-red-400 rounded opacity-0 group-hover:opacity-100 transition-opacity"
          title="Close Trade"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      )}

      <div className="p-3">
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center gap-1.5 min-w-0 flex-wrap">
            <span className="text-gray-900 dark:text-white font-bold text-sm truncate">{position.symbol}</span>
            <span className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${position.direction === 'LONG' ? 'bg-green-500/20 text-green-500' : 'bg-red-500/20 text-red-500'}`}>
              {position.direction}
            </span>
            <AssetClassBadge assetClass={position.asset_class} />
          </div>
          <div className="flex items-center gap-1 flex-shrink-0">
            {position.is_priority && <Zap className="w-3.5 h-3.5 text-amber-500" />}
            {position.is_neutral_reversal && <RefreshCw className="w-3.5 h-3.5 text-cyan-500" />}
            {hasLivePrice && <span className="w-1.5 h-1.5 bg-green-500 rounded-full animate-pulse" />}
            <span className={`text-[10px] px-1.5 py-0.5 rounded ${position.market_type === 'FUTURES' ? 'bg-purple-500/20 text-purple-400' : 'bg-blue-500/20 text-blue-400'}`}>
              {position.market_type === 'FUTURES' ? 'FUT' : 'SPOT'}
            </span>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-xs">
          <div>
            <span className="text-gray-500 dark:text-gray-500">Entry</span>
            <div className="text-gray-900 dark:text-white font-mono text-xs">{formatPrice(position.entry_price)}</div>
          </div>
          {position.confidence != null && (
            <div>
              <span className="text-gray-500 dark:text-gray-500">Confidence</span>
              <div className="text-indigo-600 dark:text-indigo-400 font-semibold text-xs">{(parseFloat(position.confidence) * 100).toFixed(0)}%</div>
            </div>
          )}
          {hasLivePrice && (
            <div>
              <span className="text-gray-500 dark:text-gray-500">Current</span>
              <div className="text-gray-900 dark:text-white font-mono text-xs">
                {formatPrice(position.current_price)}
                {priceChangePct !== 0 && (
                  <span className={`ml-1 text-[10px] ${priceChangePct >= 0 ? 'text-green-500' : 'text-red-500'}`}>
                    {priceChangePct >= 0 ? '+' : ''}{priceChangePct.toFixed(1)}%
                  </span>
                )}
              </div>
            </div>
          )}
          {position.take_profit != null && (
            <LevelCell label="TP" position={position} level={position.take_profit}
              tone="text-green-600 dark:text-green-400" />
          )}
          {position.stop_loss != null && (
            <LevelCell label="SL" position={position} level={position.stop_loss}
              tone="text-red-600 dark:text-red-400" />
          )}
          <div>
            <span className="text-gray-500 dark:text-gray-500">Size</span>
            <div className="text-gray-900 dark:text-white text-xs">${parseFloat(position.position_size).toFixed(2)}</div>
          </div>
          {hasLivePrice && (
            <div>
              <span className="text-gray-500 dark:text-gray-500">Value</span>
              <div className="text-gray-900 dark:text-white text-xs">${parseFloat(position.current_value || position.position_size).toFixed(2)}</div>
            </div>
          )}
        </div>

        <div className="flex items-center justify-between mt-2 pt-2 border-t border-gray-200 dark:border-gray-700/50">
          <div className="text-right">
            <span className={`text-sm font-bold ${pnl >= 0 ? 'text-green-500' : 'text-red-500'}`}>
              {pnl >= 0 ? '+' : ''}{pnl.toFixed(2)}
            </span>
            <span className={`ml-1 text-[10px] ${pnl >= 0 ? 'text-green-400' : 'text-red-400'}`}>
              ({pnlPct >= 0 ? '+' : ''}{pnlPct.toFixed(1)}%)
            </span>
          </div>
          <div className="flex items-start text-[10px] text-gray-500">
            <Clock className="w-3 h-3 mr-0.5 mt-0.5 flex-shrink-0" />
            <DualTime value={position.entry_time} align="right" />
          </div>
        </div>
      </div>
    </div>
  );
};

const TradeHistoryTable = ({ trades, onReplay, onJournal }) => {
  return (
    <div>
      <table className="w-full text-xs sm:text-sm">
        <thead className="bg-gray-100 dark:bg-gray-800/50">
          <tr>
            <th className="px-2 sm:px-4 py-2 sm:py-3 text-left text-[10px] sm:text-xs font-medium text-gray-600 dark:text-gray-400 uppercase">Symbol</th>
            <th className="px-2 sm:px-4 py-2 sm:py-3 text-left text-[10px] sm:text-xs font-medium text-gray-600 dark:text-gray-400 uppercase">Dir</th>
            <th className="px-2 sm:px-4 py-2 sm:py-3 text-left text-[10px] sm:text-xs font-medium text-gray-600 dark:text-gray-400 uppercase hidden sm:table-cell">Conf</th>
            <th className="px-2 sm:px-4 py-2 sm:py-3 text-left text-[10px] sm:text-xs font-medium text-gray-600 dark:text-gray-400 uppercase hidden sm:table-cell">Entry</th>
            <th className="px-2 sm:px-4 py-2 sm:py-3 text-left text-[10px] sm:text-xs font-medium text-gray-600 dark:text-gray-400 uppercase hidden md:table-cell">Exit</th>
            <th className="px-2 sm:px-4 py-2 sm:py-3 text-left text-[10px] sm:text-xs font-medium text-gray-600 dark:text-gray-400 uppercase">P/L</th>
            <th className="px-2 sm:px-4 py-2 sm:py-3 text-left text-[10px] sm:text-xs font-medium text-gray-600 dark:text-gray-400 uppercase">Status</th>
            <th className="px-2 sm:px-4 py-2 sm:py-3 text-left text-[10px] sm:text-xs font-medium text-gray-600 dark:text-gray-400 uppercase hidden lg:table-cell">Duration</th>
            <th className="px-2 sm:px-4 py-2 sm:py-3 text-left text-[10px] sm:text-xs font-medium text-gray-600 dark:text-gray-400 uppercase hidden sm:table-cell">Entry (Local / UTC)</th>
            <th className="px-2 sm:px-4 py-2 sm:py-3 text-[10px] sm:text-xs font-medium text-gray-600 dark:text-gray-400 uppercase w-8"></th>
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-200 dark:divide-gray-700">
          {trades.map((trade) => {
            const pnl = parseFloat(trade.profit_loss || 0);
            const pnlPct = parseFloat(trade.profit_loss_percentage || 0);

            return (
              <tr key={trade.id} onClick={onJournal ? () => onJournal(trade.id) : undefined}
                title={onJournal ? 'Open trade journal' : undefined}
                className={`hover:bg-gray-50 dark:hover:bg-gray-800/30 ${onJournal ? 'cursor-pointer' : ''}`}>
                <td className="px-2 sm:px-4 py-2 sm:py-3">
                  <div className="flex flex-col sm:flex-row sm:items-center gap-1">
                    <span className="text-gray-900 dark:text-white font-medium text-xs sm:text-sm">{trade.symbol}</span>
                    <div className="flex items-center gap-1 flex-wrap">
                      <AssetClassBadge assetClass={trade.asset_class} />
                      {trade.is_priority && (
                        <Zap className="w-3 h-3 text-amber-500" />
                      )}
                      {trade.is_neutral_reversal && (
                        <RefreshCw className="w-3 h-3 text-cyan-500" />
                      )}
                      {trade.skip_reason && (
                        <span
                          title={trade.skip_reason === 'streak_pause'
                            ? 'Opened during a losing-streak pause; not sent live'
                            : 'The 2-consecutive-loss circuit breaker would have skipped this trade'}
                          className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-amber-100 dark:bg-amber-500/20 text-amber-600 dark:text-amber-400"
                        >
                          {trade.skip_reason === 'streak_pause' ? 'paused' : 'skipped'}
                        </span>
                      )}
                    </div>
                  </div>
                </td>
                <td className="px-2 sm:px-4 py-2 sm:py-3">
                  <span className={`inline-block px-1.5 sm:px-2 py-0.5 sm:py-1 rounded text-[10px] sm:text-xs font-medium ${trade.direction === 'LONG' ? 'bg-green-100 dark:bg-green-500/20 text-green-600 dark:text-green-400' : 'bg-red-100 dark:bg-red-500/20 text-red-600 dark:text-red-400'}`}>
                    {trade.direction}
                  </span>
                </td>
                <td className="px-2 sm:px-4 py-2 sm:py-3 hidden sm:table-cell">
                  {trade.confidence != null
                    ? <span className="text-indigo-600 dark:text-indigo-400 font-semibold text-xs">{(parseFloat(trade.confidence) * 100).toFixed(0)}%</span>
                    : <span className="text-gray-400">-</span>}
                </td>
                <td className="px-2 sm:px-4 py-2 sm:py-3 text-gray-700 dark:text-gray-300 font-mono hidden sm:table-cell">${parseFloat(trade.entry_price).toFixed(2)}</td>
                <td className="px-2 sm:px-4 py-2 sm:py-3 text-gray-700 dark:text-gray-300 font-mono hidden md:table-cell">
                  {trade.exit_price ? `$${parseFloat(trade.exit_price).toFixed(2)}` : '-'}
                </td>
                <td className="px-2 sm:px-4 py-2 sm:py-3">
                  <div className={`font-semibold ${pnl >= 0 ? 'text-green-500' : 'text-red-500'}`}>
                    {pnl >= 0 ? '+' : ''}{pnl.toFixed(2)}
                  </div>
                  <div className={`text-[10px] ${pnl >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                    {pnlPct >= 0 ? '+' : ''}{pnlPct.toFixed(1)}%
                  </div>
                </td>
                <td className="px-2 sm:px-4 py-2 sm:py-3">
                  <span className={`inline-block px-1.5 sm:px-2 py-0.5 sm:py-1 rounded text-[10px] sm:text-xs ${trade.status === 'CLOSED_TP' ? 'bg-green-100 dark:bg-green-500/20 text-green-600' :
                    trade.status === 'CLOSED_SL' ? 'bg-red-100 dark:bg-red-500/20 text-red-600' :
                      trade.status === 'CLOSED_MANUAL' ? 'bg-yellow-100 dark:bg-yellow-500/20 text-yellow-600' :
                        'bg-gray-100 dark:bg-gray-500/20 text-gray-600'
                    }`}>
                    {trade.status?.replace('CLOSED_', '') || 'CLOSED'}
                  </span>
                </td>
                <td className="px-2 sm:px-4 py-2 sm:py-3 text-gray-500 hidden lg:table-cell">
                  {trade.duration_hours ? `${parseFloat(trade.duration_hours).toFixed(1)}h` : '-'}
                </td>
                <td className="px-2 sm:px-4 py-2 sm:py-3 text-gray-500 hidden sm:table-cell">
                  <DualTime value={trade.entry_time} />
                </td>
                <td className="px-2 sm:px-4 py-2 sm:py-3">
                  {onReplay && (
                    <button onClick={(e) => { e.stopPropagation(); onReplay(trade.id); }} title="Replay trade"
                      className="p-1 rounded hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors">
                      <CirclePlay className="w-4 h-4 text-blue-500" />
                    </button>
                  )}
                  {onJournal && (
                    <button onClick={(e) => { e.stopPropagation(); onJournal(trade.id); }} title="Open trade journal"
                      className="p-1 rounded hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors">
                      <BookOpen className="w-4 h-4 text-indigo-500" />
                    </button>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};

export default BotPerformance;
