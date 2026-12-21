import { useEffect, useRef, useState } from 'react';
import { createChart, ColorType, LineStyle, CrosshairMode } from 'lightweight-charts';
import useThemeStore from '../../store/useThemeStore';

const MAIN_HEIGHT = 440;
const PANE_HEIGHT = 120;
const BARS_BEFORE_FOCUS = 80;

const colors = (isDark) => ({
  bg: isDark ? '#0b1220' : '#ffffff',
  text: isDark ? '#94a3b8' : '#475569',
  grid: isDark ? '#1e293b' : '#f1f5f9',
  border: isDark ? '#334155' : '#e2e8f0',
});

const chartOptions = (isDark, height, showTime) => {
  const c = colors(isDark);
  return {
    height,
    layout: { background: { type: ColorType.Solid, color: c.bg }, textColor: c.text, fontSize: 11 },
    grid: { vertLines: { color: c.grid }, horzLines: { color: c.grid } },
    crosshair: { mode: CrosshairMode.Normal },
    rightPriceScale: { borderColor: c.border, minimumWidth: 80 },
    timeScale: { borderColor: c.border, timeVisible: true, secondsVisible: false, visible: showTime },
  };
};

const pricePrecision = (candles) => {
  const last = candles.length ? candles[candles.length - 1].close : 1;
  if (last >= 1000) return 1;
  if (last >= 10) return 2;
  if (last >= 0.1) return 4;
  return 6;
};

const snapTime = (times, t) => {
  let lo = 0;
  let hi = times.length - 1;
  if (hi < 0 || t < times[0]) return null;
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    if (times[mid] <= t) lo = mid; else hi = mid - 1;
  }
  return times[lo];
};

const snapMarkers = (markers, candles) => {
  const times = candles.map((c) => c.time);
  return (markers || [])
    .map((m) => ({ ...m, time: snapTime(times, m.time) }))
    .filter((m) => m.time !== null)
    .sort((a, b) => a.time - b.time);
};

const focusRange = (candles, focusTime) => {
  const n = candles.length;
  if (!n || !focusTime) return null;
  const idx = candles.findIndex((c) => c.time >= focusTime);
  const at = idx < 0 ? n - 1 : idx;
  return { from: Math.max(0, at - BARS_BEFORE_FOCUS), to: n + 3 };
};

const addLine = (chart, s, priceFormat) => chart.addLineSeries({
  color: s.color,
  lineWidth: s.width || 1,
  lineStyle: s.dashed ? LineStyle.Dashed : LineStyle.Solid,
  priceLineVisible: false,
  lastValueVisible: false,
  crosshairMarkerVisible: false,
  title: '',
  ...(priceFormat ? { priceFormat } : {}),
});

const addSeries = (chart, s, priceFormat) => {
  if (s.type === 'histogram') {
    const hist = chart.addHistogramSeries({ color: s.color, priceLineVisible: false, lastValueVisible: false });
    hist.setData(s.data.map((p) => ({ ...p, color: p.color || (p.value >= 0 ? 'rgba(34,197,94,0.6)' : 'rgba(239,68,68,0.6)') })));
    return hist;
  }
  const line = addLine(chart, s, priceFormat);
  line.setData(s.data);
  return line;
};

const addLevels = (series, levels) => {
  (levels || []).forEach((lv) => series.createPriceLine({
    price: lv.price,
    color: lv.color,
    lineWidth: 1,
    lineStyle: lv.dashed ? LineStyle.Dashed : LineStyle.Solid,
    axisLabelVisible: true,
    title: lv.label,
  }));
};

const addZone = (chart, zone, priceFormat) => {
  const edge = (value) => {
    const s = addLine(chart, { color: '#818cf8', width: 2, dashed: false }, priceFormat);
    s.setData([{ time: zone.from, value }, { time: zone.to, value }]);
    return s;
  };
  return [edge(zone.low), edge(zone.high)];
};

const addVolume = (chart, volume) => {
  const vol = chart.addHistogramSeries({ priceScaleId: 'vol', priceFormat: { type: 'volume' }, priceLineVisible: false, lastValueVisible: false });
  chart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
  vol.setData(volume || []);
  return vol;
};

const buildMain = (container, data, isDark) => {
  const chart = createChart(container, { ...chartOptions(isDark, MAIN_HEIGHT, true), width: container.clientWidth });
  const precision = pricePrecision(data.candles);
  const priceFormat = { type: 'price', precision, minMove: 1 / 10 ** precision };
  const candles = chart.addCandlestickSeries({
    upColor: '#22c55e', downColor: '#ef4444', borderVisible: false,
    wickUpColor: '#22c55e', wickDownColor: '#ef4444', priceFormat,
  });
  candles.setData(data.candles);
  addVolume(chart, data.volume);
  const overlays = {};
  (data.overlays || []).forEach((o) => { overlays[o.id] = addSeries(chart, o, priceFormat); });
  (data.zones || []).forEach((z) => addZone(chart, z, priceFormat));
  addLevels(candles, data.levels);
  candles.setMarkers(snapMarkers(data.markers, data.candles));
  return { chart, overlays };
};

const alignToCandles = (chart, candles) => {
  const anchor = chart.addLineSeries({ visible: false, priceLineVisible: false, lastValueVisible: false });
  anchor.setData(candles.map((c) => ({ time: c.time })));
};

const buildPane = (container, pane, candles, isDark, isLast) => {
  const chart = createChart(container, { ...chartOptions(isDark, PANE_HEIGHT, isLast), width: container.clientWidth });
  alignToCandles(chart, candles);
  const first = (pane.series || []).map((s) => addSeries(chart, s))[0];
  if (first) addLevels(first, (pane.levels || []).map((lv) => ({ ...lv, color: '#64748b', dashed: true })));
  return chart;
};

const syncTimeScales = (charts) => {
  let syncing = false;
  charts.forEach((source) => {
    source.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (syncing || !range) return;
      syncing = true;
      charts.filter((c) => c !== source).forEach((c) => c.timeScale().setVisibleLogicalRange(range));
      syncing = false;
    });
  });
};

const watchWidth = (containers, charts) => {
  const observer = new ResizeObserver(() => {
    charts.forEach((c, i) => c.applyOptions({ width: containers[i].clientWidth }));
  });
  containers.forEach((el) => observer.observe(el));
  return observer;
};

const Legend = ({ overlays, hidden, onToggle }) => (
  <div className="flex flex-wrap gap-2 px-3 py-2 text-[11px]">
    {overlays.map((o) => (
      <button key={o.id} type="button" onClick={() => onToggle(o.id)}
        className={`flex items-center gap-1.5 px-2 py-0.5 rounded border border-gray-200 dark:border-gray-700 ${hidden[o.id] ? 'opacity-40' : ''}`}>
        <span className="inline-block w-3 h-0.5" style={{ background: o.color }} />
        <span className="text-gray-700 dark:text-gray-300">{o.label}</span>
      </button>
    ))}
  </div>
);

const PaneLabel = ({ pane }) => (
  <div className="flex flex-wrap items-center gap-3 px-3 pt-1 text-[11px] text-gray-500 dark:text-gray-400">
    <span className="font-medium">{pane.label}</span>
    {(pane.series || []).map((s) => (
      <span key={s.id} className="flex items-center gap-1">
        <span className="inline-block w-3 h-0.5" style={{ background: s.color }} />{s.label}
      </span>
    ))}
  </div>
);

/**
 * TradingView-style journal chart: candles, the bot's indicators,
 * entry/stop/target lines, markers and synced indicator panes.
 * @param {{data: object}} props Chart payload from /journal/.../chart/.
 * @returns {JSX.Element} The chart stack.
 */
const JournalChart = ({ data }) => {
  const { theme } = useThemeStore();
  const isDark = theme === 'dark';
  const mainRef = useRef(null);
  const paneRefs = useRef([]);
  const overlaysRef = useRef({});
  const [hidden, setHidden] = useState({});

  useEffect(() => {
    if (!data?.candles?.length || !mainRef.current) return undefined;
    const { chart, overlays } = buildMain(mainRef.current, data, isDark);
    overlaysRef.current = overlays;
    const panes = (data.panes || []).map((p, i, all) => buildPane(paneRefs.current[i], p, data.candles, isDark, i === all.length - 1));
    const charts = [chart, ...panes];
    if (panes.length) chart.applyOptions({ timeScale: { visible: false } });
    syncTimeScales(charts);
    const range = focusRange(data.candles, data.focus_time);
    if (range) chart.timeScale().setVisibleLogicalRange(range); else chart.timeScale().fitContent();
    const observer = watchWidth([mainRef.current, ...paneRefs.current.slice(0, panes.length)], charts);
    return () => { observer.disconnect(); charts.forEach((c) => c.remove()); };
  }, [data, isDark]);

  useEffect(() => {
    Object.entries(overlaysRef.current).forEach(([id, s]) => s.applyOptions({ visible: !hidden[id] }));
  }, [hidden, data]);

  if (!data?.candles?.length) {
    return <div className="h-64 flex items-center justify-center text-sm text-gray-500">No candles available.</div>;
  }

  return (
    <div>
      <Legend overlays={data.overlays || []} hidden={hidden} onToggle={(id) => setHidden((h) => ({ ...h, [id]: !h[id] }))} />
      <div ref={mainRef} className="w-full" />
      {(data.panes || []).map((pane, i) => (
        <div key={pane.id} className="border-t border-gray-200 dark:border-gray-800">
          <PaneLabel pane={pane} />
          <div ref={(el) => { paneRefs.current[i] = el; }} className="w-full" />
        </div>
      ))}
    </div>
  );
};

export default JournalChart;
