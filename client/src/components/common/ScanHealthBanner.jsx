import { useEffect, useState } from 'react';
import axios from 'axios';
import { Activity, AlertTriangle } from 'lucide-react';
import VolPauseStatus from './VolPauseStatus';

const baseURL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';
const REFRESH_MS = 5 * 60 * 1000;

const STYLES = {
  ok: 'bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300',
  warning: 'bg-amber-500/10 border-amber-500/40 text-amber-700 dark:text-amber-300',
  bad: 'bg-rose-500/10 border-rose-500/40 text-rose-700 dark:text-rose-300',
  stale: 'bg-rose-500/10 border-rose-500/40 text-rose-700 dark:text-rose-300',
};

/**
 * One-line description of the scan coverage.
 * @param {object} scan Scan block from the scan-health endpoint.
 * @returns {string} Message.
 */
const message = (scan) => {
  if (!scan.last_run) return 'No scans recorded yet: the scanner has not run since the last restart.';
  const share = `${scan.ran} of ${scan.due} scheduled scans ran in the last ${scan.window_hours}h (${Math.round(scan.ratio * 100)}%)`;
  if (scan.status === 'stale') return `Scanner idle: last scan ${Math.round(scan.minutes_since_last)} min ago. ${share}.`;
  if (scan.status === 'ok') return `${share}.`;
  return `${share}; longest gap ${Math.round(scan.largest_gap_minutes)} min. Missed scans mean missed signals: keep the host awake.`;
};

/**
 * Banner showing whether the bot's scheduled scans actually ran, plus
 * the volatility pause status when the endpoint reports one.
 * @param {object} props Component props.
 * @param {string} props.url Endpoint path, e.g. "/daytrade/scan-health/".
 * @returns {JSX.Element|null} Banners, or nothing until data arrives.
 */
const ScanHealthBanner = ({ url }) => {
  const [data, setData] = useState(null);

  useEffect(() => {
    let alive = true;
    const load = () => axios.get(`${baseURL}${url}`)
      .then((res) => { if (alive) setData(res.data); })
      .catch(() => { if (alive) setData(null); });
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => { alive = false; clearInterval(timer); };
  }, [url]);

  if (!data?.scan) return null;
  const { scan } = data;
  const Icon = scan.status === 'ok' ? Activity : AlertTriangle;
  return (
    <>
      <div className={`mb-4 flex items-start gap-2 rounded-lg border px-3 py-2 text-xs sm:text-sm ${STYLES[scan.status] || STYLES.warning}`}>
        <Icon className="w-4 h-4 mt-0.5 flex-shrink-0" />
        <span>{message(scan)}</span>
      </div>
      <VolPauseStatus pause={data.vol_pause} />
    </>
  );
};

export default ScanHealthBanner;
