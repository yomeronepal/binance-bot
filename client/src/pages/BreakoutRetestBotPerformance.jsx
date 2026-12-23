import BotPerformance from './BotPerformance';

const BREAKOUT_RETEST_SOURCE = {
  title: 'Breakout Retest Bot (15m)',
  subtitle: '15m volume breakout with the 1h EMA50/200 trend · retest + confirmation candle · stop ≥ 3%, target 2R, 5-day time exit · longs only when BTC > 50-day avg — paper only',
  summaryUrl: '/breakout-retest/summary/',
  positionsUrl: '/breakout-retest/positions/',
  listUrl: '/breakout-retest/trades/',
  closeUrl: (id) => `/breakout-retest/trades/${id}/close/`,
  storagePrefix: 'breakout_retest_perf_',
  journalBot: 'breakout',
  backtestBot: 'breakout',
  features: { filters: true, windowFilters: false, sessionWindows: false, export: false, report: false, graphs: false, replay: false },
};

const BreakoutRetestBotPerformance = () => <BotPerformance source={BREAKOUT_RETEST_SOURCE} />;

export default BreakoutRetestBotPerformance;
