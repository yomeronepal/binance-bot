import BotPerformance from './BotPerformance';

const DAYTRADE_SOURCE = {
  title: 'Day-Trade Bot',
  subtitle: '15m Market Structure Pullback — automated paper trading ($100 margin · 10x)',
  summaryUrl: '/daytrade/summary/',
  positionsUrl: '/daytrade/positions/',
  listUrl: '/daytrade/trades/',
  exportUrl: '/daytrade/export/',
  reportUrl: '/daytrade/report/',
  closeUrl: (id) => `/daytrade/trades/${id}/close/`,
  sessionsUrl: '/daytrade/sessions/',
  storagePrefix: 'daytrade_perf_',
  journalBot: 'daytrade',
  backtestBot: 'daytrade',
  scanHealthUrl: '/daytrade/scan-health/',
  features: { filters: true, windowFilters: false, sessionWindows: true, export: false, report: true, graphs: true, replay: false },
};

const DayTradeBotPerformance = () => <BotPerformance source={DAYTRADE_SOURCE} />;

export default DayTradeBotPerformance;
