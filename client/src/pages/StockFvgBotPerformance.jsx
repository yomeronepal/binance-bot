import { useParams } from 'react-router-dom';
import BotPerformance from './BotPerformance';

const SUBTITLES = {
  A: 'Daily FVG long on Binance stock perps · buy limit at the gap bottom (20 sessions) · 2.5% stop, 5% target, stop to entry at +1R · max 5 open, 0.5% risk — paper only',
  B: 'Daily FVG long on Binance stock perps · buy limit at the gap middle (10 sessions) · 0.75 ATR stop, 3R target, stop to entry at +1R · max 5 open, 0.5% risk — paper only',
};

const sourceFor = (variant) => ({
  title: `Stock FVG Bot ${variant} (daily)`,
  subtitle: SUBTITLES[variant] || '',
  summaryUrl: `/stock-fvg/${variant}/summary/`,
  positionsUrl: `/stock-fvg/${variant}/positions/`,
  listUrl: `/stock-fvg/${variant}/trades/`,
  closeUrl: (id) => `/stock-fvg/${variant}/trades/${id}/close/`,
  storagePrefix: `stock_fvg_${variant}_perf_`,
  journalBot: 'stockfvg',
  backtestBot: `stock-fvg-${variant}`,
  features: { filters: true, windowFilters: false, sessionWindows: false, export: false, report: false, graphs: false, replay: false },
});

const StockFvgBotPerformance = () => {
  const { variant = 'A' } = useParams();
  const key = variant.toUpperCase();
  return <BotPerformance key={key} source={sourceFor(key)} />;
};

export default StockFvgBotPerformance;
