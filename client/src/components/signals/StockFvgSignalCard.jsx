import { useNavigate } from 'react-router-dom';
import { TrendingUp, Clock, Hourglass } from 'lucide-react';

const formatPrice = (price) => {
  if (price === null || price === undefined) return 'N/A';
  const n = parseFloat(price);
  if (Number.isNaN(n)) return 'N/A';
  if (n >= 1000) return n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (n >= 1) return n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return n.toLocaleString(undefined, { minimumFractionDigits: 4, maximumFractionDigits: 6 });
};

const STATUS = {
  PENDING: ['Order waiting', 'bg-blue-500/20 text-blue-500'],
  FILLED: ['Filled', 'bg-emerald-500/20 text-emerald-500'],
  EXPIRED: ['Expired', 'bg-gray-400/20 text-gray-400'],
};

const SKIPS = {
  market_filter: 'Skipped · SPY < 200d',
  ticker_busy: 'Skipped · already in stock',
  slots_full: 'Skipped · 5 open',
  bad_stop: 'Skipped · bad stop',
};

const statusChip = (plan) => {
  if (plan.status === 'SKIPPED') return [SKIPS[plan.skip_reason] || 'Skipped', 'bg-amber-500/20 text-amber-500'];
  return STATUS[plan.status] || [plan.status, 'bg-gray-400/20 text-gray-400'];
};

const GapBar = ({ value }) => {
  const pct = Math.min(100, (Number(value) || 0) / 1.5 * 100);
  const color = value >= 1 ? 'from-emerald-400 to-emerald-600' : value >= 0.5 ? 'from-yellow-400 to-amber-500' : 'from-sky-400 to-sky-600';
  return (
    <div className="flex items-center gap-2" title="Gap size in ATRs (bigger gaps are taken first)">
      <span className="text-[10px] text-gray-500 dark:text-gray-400 uppercase tracking-wider w-8">Gap</span>
      <div className="flex-1 h-1.5 bg-gray-200 dark:bg-gray-700 rounded-full overflow-hidden">
        <div className={`h-full rounded-full bg-gradient-to-r ${color} transition-all duration-700`} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs font-bold text-gray-900 dark:text-white w-14 text-right">{Number(value).toFixed(2)} ATR</span>
    </div>
  );
};

const MetricPill = ({ label, value, sub, color = 'text-gray-900 dark:text-white' }) => (
  <div className="flex flex-col items-center p-2 bg-gray-50 dark:bg-gray-900/40 rounded-lg flex-1 min-w-0">
    <span className="text-[10px] text-gray-500 dark:text-gray-400 uppercase tracking-wider">{label}</span>
    <span className={`text-sm font-bold truncate ${color}`}>{value}</span>
    {sub && <span className="text-[10px] text-gray-500 dark:text-gray-400">{sub}</span>}
  </div>
);

const shortDate = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString([], { month: 'short', day: 'numeric' });

const expiryText = (plan) => {
  if (plan.sessions_left === null || plan.sessions_left === undefined) return null;
  if (plan.sessions_left <= 0) return 'Expires at the next scan';
  const unit = plan.sessions_left === 1 ? 'session' : 'sessions';
  return `Expires in ${plan.sessions_left} ${unit} · last day ${shortDate(plan.expires_on)}`;
};

const ExpiryLine = ({ plan }) => {
  const text = expiryText(plan);
  if (!text) return null;
  const urgent = plan.sessions_left <= 2;
  return (
    <div className={`flex items-center gap-1 text-[10px] ${urgent ? 'text-amber-500' : 'text-gray-500 dark:text-gray-400'}`}>
      <Hourglass className="w-3 h-3" />{text}
    </div>
  );
};

const PlanBlock = ({ name, plan, onOpen }) => {
  if (!plan) return null;
  const [label, style] = statusChip(plan);
  return (
    <div onClick={(e) => { e.stopPropagation(); onOpen(plan.id); }} className="rounded-lg border border-gray-200 dark:border-gray-700/60 p-2 space-y-1.5 hover:border-indigo-400/60">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold text-gray-900 dark:text-white">Bot {name}</span>
        <span className={`text-[10px] px-1.5 py-0.5 rounded ${style}`}>{label}</span>
      </div>
      <div className="flex gap-1.5">
        <MetricPill label="Buy" value={formatPrice(plan.limit)} />
        <MetricPill label="Stop" value={formatPrice(plan.stop)} color="text-rose-500" />
        <MetricPill label="Target" value={formatPrice(plan.target)} color="text-emerald-500" />
      </div>
      <div className="flex items-center justify-between">
        <ExpiryLine plan={plan} />
        <span className="text-[10px] text-gray-500 dark:text-gray-400 ml-auto">risk {plan.risk_pct}% · R:R 1:{name === 'A' ? '2' : '3'}</span>
      </div>
    </div>
  );
};

const distanceText = (pct) => {
  if (pct === null || pct === undefined) return '';
  return pct >= 0 ? 'in the gap' : `${Math.abs(pct).toFixed(1)}% above gap`;
};

/**
 * Card for one stock's daily FVG signal with both bots' plans.
 * @param {{signal: object}} props Row from /stock-fvg/signals/.
 * @returns {JSX.Element} The signal card.
 */
const StockFvgSignalCard = ({ signal }) => {
  const navigate = useNavigate();
  const open = (orderId) => navigate(`/journal/stockfvg/signal/${orderId}`);
  const first = signal.variants.A || signal.variants.B;

  return (
    <div onClick={() => first && open(first.id)} title="Open trade journal"
      className="relative cursor-pointer bg-white dark:bg-gray-800/90 backdrop-blur-sm rounded-xl border border-emerald-500/30 hover:shadow-xl transition-all duration-300 overflow-hidden group">
      <div className="absolute inset-0 bg-gradient-to-br from-emerald-500/20 via-transparent to-transparent opacity-0 group-hover:opacity-100 transition-opacity duration-500 pointer-events-none" />
      <div className="relative p-4 space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 min-w-0">
            <span className="font-bold text-gray-900 dark:text-white truncate">{signal.ticker}</span>
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-emerald-500/20 text-emerald-500">
              <TrendingUp className="w-3 h-3" />LONG
            </span>
          </div>
          <span className="text-[10px] px-1.5 py-0.5 rounded bg-purple-500/20 text-purple-400" title={signal.symbol}>STOCK PERP</span>
        </div>

        <GapBar value={signal.gap_atr} />

        <div className="flex gap-2">
          <MetricPill label="Signal close" value={formatPrice(signal.signal_close)} />
          <MetricPill label="Price now" value={formatPrice(signal.price)} sub={distanceText(signal.to_gap_pct)} />
        </div>

        <PlanBlock name="A" plan={signal.variants.A} onOpen={open} />
        <PlanBlock name="B" plan={signal.variants.B} onOpen={open} />

        <div className="flex items-center justify-between pt-2 border-t border-gray-200 dark:border-gray-700/50 text-xs">
          <span className="text-gray-500 dark:text-gray-400">Gap <span className="font-semibold text-gray-900 dark:text-white">{formatPrice(signal.gap_low)} – {formatPrice(signal.gap_high)}</span></span>
          <span className="flex items-center gap-1 text-gray-500 dark:text-gray-400">
            <Clock className="w-3 h-3" />{signal.signal_date}
          </span>
        </div>
      </div>
    </div>
  );
};

export default StockFvgSignalCard;
