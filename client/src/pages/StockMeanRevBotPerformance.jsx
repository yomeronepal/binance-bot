import BotPerformance from './BotPerformance';

const STOCK_MEANREV_SOURCE = {
  title: 'Stock Mean-Reversion Bot (daily)',
  subtitle: 'Binance stock perps · buy 2-day RSI < 5 closing near the day low, above 200-day avg · exit above 5-day avg or 10 sessions · max 5 positions, 1x — paper only',
  summaryUrl: '/stock-meanrev/summary/',
  positionsUrl: '/stock-meanrev/positions/',
  listUrl: '/stock-meanrev/trades/',
  closeUrl: (id) => `/stock-meanrev/trades/${id}/close/`,
  storagePrefix: 'stock_meanrev_perf_',
  backtestBot: 'stock-meanrev',
  features: { filters: true, windowFilters: false, sessionWindows: false, export: false, report: false, graphs: false, replay: false },
};

const StockMeanRevBotPerformance = () => <BotPerformance source={STOCK_MEANREV_SOURCE} />;

export default StockMeanRevBotPerformance;
