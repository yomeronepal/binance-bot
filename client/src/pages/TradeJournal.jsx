import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, BookOpen, ExternalLink, RefreshCw, CandlestickChart, Maximize2 } from 'lucide-react';
import api from '../services/api';
import { useAuthStore } from '../store/useAuthStore';
import JournalChart, { JournalChartFullscreen } from '../components/journal/JournalChart';
import { Card, NotesPanel, PlanPanel, PositionPanel, TimelinePanel, WhyPanel } from '../components/journal/JournalPanels';

const REFRESH_MS = 30000;

const tradingViewUrl = (doc) => {
  const symbol = doc.bot === 'stockfvg' ? doc.symbol : `BINANCE:${doc.symbol}.P`;
  return `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(symbol)}`;
};

const TIMEFRAME_LABELS = { '5m': '5m', '15m': '15m', '1h': '1H', '4h': '4H', '1d': '1D', '1D': '1D' };

const chartParams = (tf) => (tf ? { params: { tf } } : undefined);

/**
 * Loads the journal document and chart, with a switchable chart
 * timeframe that ignores replies to superseded requests.
 * @param {string} bot Bot key.
 * @param {string} kind 'signal' or 'trade'.
 * @param {string} id Record id.
 * @returns {object} Journal state and loaders.
 */
const useJournal = (bot, kind, id) => {
  const base = `/journal/${bot}/${kind}/${id}/`;
  const [doc, setDoc] = useState(null);
  const [chart, setChart] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [chartLoading, setChartLoading] = useState(false);
  const chartRequest = useRef(0);
  const picked = useRef({ base, tf: null });

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const ticket = ++chartRequest.current;
    const tf = picked.current.base === base ? picked.current.tf : null;
    try {
      const [d, c] = await Promise.all([api.get(base), api.get(`${base}chart/`, chartParams(tf))]);
      setDoc(d.data);
      if (ticket === chartRequest.current) setChart(c.data);
    } catch (err) {
      setError(err.response?.data?.detail || err.message);
    } finally {
      setLoading(false);
    }
  }, [base]);

  const changeTimeframe = useCallback(async (next) => {
    picked.current = { base, tf: next };
    setChartLoading(true);
    const ticket = ++chartRequest.current;
    try {
      const c = await api.get(`${base}chart/`, chartParams(next));
      if (ticket === chartRequest.current) setChart(c.data);
    } catch (err) {
      if (ticket === chartRequest.current) setError(err.response?.data?.detail || err.message);
    } finally {
      if (ticket === chartRequest.current) setChartLoading(false);
    }
  }, [base]);

  const refreshPosition = useCallback(async () => {
    try {
      const d = await api.get(base);
      setDoc(d.data);
    } catch {
      return;
    }
  }, [base]);

  return { base, doc, chart, error, loading, chartLoading, load, changeTimeframe, refreshPosition };
};

/**
 * Buttons that switch the chart's candle timeframe.
 * @param {{chart: object, busy: boolean, onChange: Function}} props
 *   Chart payload (timeframe and timeframes), loading flag and
 *   change handler.
 * @returns {JSX.Element|null} The toggle, or null for one timeframe.
 */
const TimeframeToggle = ({ chart, busy, onChange }) => {
  const options = chart?.timeframes || [];
  if (options.length < 2) return null;
  return (
    <div className="flex items-center gap-1.5">
      {busy && <RefreshCw className="w-3.5 h-3.5 animate-spin text-gray-400" />}
      <div className="flex rounded-lg bg-gray-100 dark:bg-gray-700/60 p-0.5">
        {options.map((option) => (
          <button key={option} type="button" disabled={busy} onClick={() => option !== chart.timeframe && onChange(option)}
            className={`px-2 py-0.5 text-xs font-medium rounded-md transition-colors disabled:cursor-wait ${option === chart.timeframe
              ? 'bg-indigo-600 text-white'
              : 'text-gray-600 dark:text-gray-300 hover:bg-gray-200 dark:hover:bg-gray-600'}`}>
            {TIMEFRAME_LABELS[option] || option}
          </button>
        ))}
      </div>
    </div>
  );
};

const DirectionBadge = ({ direction }) => (
  <span className={`px-2 py-0.5 rounded text-xs font-semibold ${direction === 'LONG' ? 'bg-emerald-500/15 text-emerald-500' : 'bg-red-500/15 text-red-500'}`}>
    {direction}
  </span>
);

const Header = ({ doc, loading, onBack, onRefresh }) => (
  <div className="flex items-start justify-between gap-3 flex-wrap mb-4">
    <div className="flex items-start gap-3">
      <button type="button" onClick={onBack} className="mt-1 p-1.5 rounded-lg border border-gray-200 dark:border-gray-700 text-gray-500 hover:text-gray-900 dark:hover:text-white">
        <ArrowLeft className="w-4 h-4" />
      </button>
      <div>
        <div className="flex items-center gap-2 flex-wrap">
          <BookOpen className="w-5 h-5 text-indigo-500" />
          <h1 className="text-xl sm:text-2xl font-bold text-gray-900 dark:text-white">{doc.symbol}</h1>
          {doc.perp_symbol && <span className="text-xs text-gray-500">{doc.perp_symbol}</span>}
          <DirectionBadge direction={doc.direction} />
          <span className="text-xs px-2 py-0.5 rounded bg-gray-500/15 text-gray-500">{doc.status}</span>
        </div>
        <p className="text-xs sm:text-sm text-gray-500 dark:text-gray-400 mt-0.5">
          Trade journal · {doc.bot_label} · {doc.timeframe} · signal {doc.signal_time ? new Date(doc.signal_time).toLocaleString() : '—'}
        </p>
      </div>
    </div>
    <div className="flex items-center gap-2">
      <a href={tradingViewUrl(doc)} target="_blank" rel="noreferrer"
        className="flex items-center gap-1.5 text-sm px-3 py-2 rounded-lg border border-gray-300 dark:border-gray-600 text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700">
        <ExternalLink className="w-4 h-4" />Open in TradingView
      </a>
      <button type="button" onClick={onRefresh} disabled={loading}
        className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-700 text-white px-3 py-2 rounded-lg text-sm disabled:opacity-50">
        <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
      </button>
    </div>
  </div>
);

const RelatedLinks = ({ doc, onOpen }) => {
  const { signal_id: signalId, trade_id: tradeId } = doc.related || {};
  const other = doc.kind === 'signal' ? tradeId && ['trade', tradeId, 'Open the trade'] : signalId && ['signal', signalId, 'Open the signal'];
  if (!other) return null;
  return (
    <button type="button" onClick={() => onOpen(other[0], other[1])} className="text-xs text-indigo-500 hover:underline">
      {other[2]} →
    </button>
  );
};

const ChartActions = ({ doc, onOpen, onFull, toggle }) => (
  <div className="flex items-center gap-3 flex-wrap justify-end">
    {toggle}
    <RelatedLinks doc={doc} onOpen={onOpen} />
    <button type="button" onClick={onFull} title="Full screen"
      className="flex items-center gap-1 text-xs px-2 py-1 rounded border border-gray-300 dark:border-gray-600 text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700">
      <Maximize2 className="w-3.5 h-3.5" />Full screen
    </button>
  </div>
);

/**
 * Trade journal page for a bot signal or paper trade.
 * @returns {JSX.Element} The journal view.
 */
const TradeJournal = () => {
  const { bot, kind, id } = useParams();
  const navigate = useNavigate();
  const { isAuthenticated } = useAuthStore();
  const { base, doc, chart, error, loading, chartLoading, load, changeTimeframe, refreshPosition } = useJournal(bot, kind, id);
  const [full, setFull] = useState(false);
  const closeFull = useCallback(() => setFull(false), []);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (!doc?.position?.is_open) return undefined;
    const timer = setInterval(() => { if (!document.hidden) refreshPosition(); }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [doc?.position?.is_open, refreshPosition]);

  const shell = 'min-h-screen bg-gray-50 dark:bg-gradient-to-br dark:from-gray-900 dark:via-gray-800 dark:to-gray-900 px-4 py-4 sm:p-6';
  if (error && !doc) {
    return <div className={shell}><div className="max-w-3xl mx-auto bg-red-500/10 border border-red-500/30 rounded-lg p-4 text-red-500 text-sm">{error}</div></div>;
  }
  if (!doc) {
    return <div className={shell}><div className="max-w-7xl mx-auto text-sm text-gray-500 flex items-center gap-2"><RefreshCw className="w-4 h-4 animate-spin" />Loading journal…</div></div>;
  }

  const toggle = <TimeframeToggle chart={chart} busy={chartLoading} onChange={changeTimeframe} />;
  const tfLabel = TIMEFRAME_LABELS[chart?.timeframe] || chart?.timeframe || doc.timeframe;

  return (
    <div className={shell}>
      <div className="max-w-7xl mx-auto">
        <Header doc={doc} loading={loading} onBack={() => navigate(-1)} onRefresh={load} />
        {full && chart && (
          <JournalChartFullscreen data={chart} onClose={closeFull} controls={toggle}
            title={`${doc.symbol} · ${doc.direction} · ${doc.bot_label} · ${tfLabel}`} />
        )}
        {error && <div className="bg-amber-500/10 border border-amber-500/30 rounded-lg p-3 text-amber-600 text-sm mb-4">{error}</div>}
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2 space-y-4">
            <Card title="Chart" icon={CandlestickChart}
              right={<ChartActions doc={doc} toggle={toggle} onOpen={(k, pk) => navigate(`/journal/${bot}/${k}/${pk}`)} onFull={() => setFull(true)} />}>
              <div className="-m-4">
                <JournalChart data={chart} />
              </div>
              {chart?.note && <p className="text-[11px] text-gray-400 mt-6">{chart.note}</p>}
            </Card>
            <WhyPanel doc={doc} />
          </div>
          <div className="space-y-4">
            <PositionPanel position={doc.position} />
            <PlanPanel plan={doc.plan} />
            <TimelinePanel events={doc.timeline} />
            <NotesPanel noteUrl={`${base}note/`} isAuthenticated={isAuthenticated} />
          </div>
        </div>
      </div>
    </div>
  );
};

export default TradeJournal;
