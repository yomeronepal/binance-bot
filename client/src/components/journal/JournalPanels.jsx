import { useEffect, useState } from 'react';
import { CheckCircle2, XCircle, Info, Target, ShieldAlert, Clock, NotebookPen, Save } from 'lucide-react';
import api from '../../services/api';

const fmt = (v, digits) => {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
  const n = Number(v);
  const d = digits ?? (Math.abs(n) >= 1000 ? 2 : Math.abs(n) >= 10 ? 2 : Math.abs(n) >= 0.1 ? 4 : 6);
  return n.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
};

const money = (v) => (v === null || v === undefined ? '—' : `${Number(v) >= 0 ? '+' : '−'}$${fmt(Math.abs(Number(v)), 2)}`);

const tone = (v) => {
  if (v === null || v === undefined) return 'text-gray-500';
  return Number(v) >= 0 ? 'text-emerald-500' : 'text-red-500';
};

export const Card = ({ title, icon: Icon, children, right }) => (
  <div className="bg-white dark:bg-gray-800/60 border border-gray-200 dark:border-gray-700 rounded-lg">
    <div className="flex items-center justify-between px-4 py-2.5 border-b border-gray-200 dark:border-gray-700">
      <div className="flex items-center gap-2 text-sm font-semibold text-gray-900 dark:text-white">
        {Icon && <Icon className="w-4 h-4 text-indigo-500" />}{title}
      </div>
      {right}
    </div>
    <div className="p-4">{children}</div>
  </div>
);

const ReasonIcon = ({ passed }) => {
  if (passed === true) return <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />;
  if (passed === false) return <XCircle className="w-4 h-4 text-red-500 shrink-0" />;
  return <Info className="w-4 h-4 text-gray-400 shrink-0" />;
};

const KIND_LABEL = { gate: 'Required', score: 'Adds points', info: 'Info' };

const ReasonRow = ({ r }) => (
  <tr className="border-t border-gray-100 dark:border-gray-700/50 align-top">
    <td className="py-2 pr-2"><ReasonIcon passed={r.passed} /></td>
    <td className="py-2 pr-3">
      <div className="text-sm font-medium text-gray-900 dark:text-white">{r.label}</div>
      <div className="text-[10px] uppercase tracking-wide text-gray-400">{KIND_LABEL[r.kind] || r.kind}</div>
    </td>
    <td className="py-2 pr-3 text-sm text-gray-700 dark:text-gray-300">{r.value}</td>
    <td className="py-2 text-xs text-gray-500 dark:text-gray-400">{r.rule}</td>
  </tr>
);

/**
 * Checklist of every rule the bot checked.
 * @param {{doc: object}} props Journal document.
 * @returns {JSX.Element} The "why" card.
 */
export const WhyPanel = ({ doc }) => (
  <Card title="Why this signal fired" icon={CheckCircle2}>
    <p className="text-sm text-gray-700 dark:text-gray-300 mb-3 leading-relaxed">{doc.summary}</p>
    {doc.reasons?.length ? (
      <div className="overflow-x-auto">
        <table className="w-full">
          <thead>
            <tr className="text-left text-[11px] uppercase text-gray-400">
              <th className="pb-1 w-6" /><th className="pb-1">Check</th><th className="pb-1">Measured</th><th className="pb-1">Rule</th>
            </tr>
          </thead>
          <tbody>{doc.reasons.map((r) => <ReasonRow key={r.label} r={r} />)}</tbody>
        </table>
      </div>
    ) : <p className="text-sm text-gray-500">No signal details stored for this trade.</p>}
    {doc.reasons_note && <p className="text-[11px] text-gray-400 mt-3">{doc.reasons_note}</p>}
  </Card>
);

const PlanRow = ({ label, value, className = '' }) => (
  <div className="flex items-start justify-between gap-3 py-1.5 border-b border-gray-100 dark:border-gray-700/50 last:border-0">
    <span className="text-xs text-gray-500 dark:text-gray-400">{label}</span>
    <span className={`text-sm text-right text-gray-900 dark:text-white ${className}`}>{value}</span>
  </div>
);

const RuleList = ({ title, items }) => (
  <div className="mt-3">
    <div className="text-[11px] uppercase tracking-wide text-gray-400 mb-1">{title}</div>
    <ul className="space-y-1">
      {(items || []).map((t) => <li key={t} className="text-xs text-gray-600 dark:text-gray-300 flex gap-1.5"><span className="text-indigo-400">•</span>{t}</li>)}
    </ul>
  </div>
);

/**
 * Entry, stop, target and management rules.
 * @param {{plan: object}} props Plan from the journal document.
 * @returns {JSX.Element} The plan card.
 */
export const PlanPanel = ({ plan }) => {
  if (!plan) return null;
  return (
    <Card title="Strategy to trade" icon={Target}>
      <PlanRow label="Entry" value={<><div>{fmt(plan.entry)}</div><div className="text-[11px] text-gray-500">{plan.entry_type}</div></>} />
      <PlanRow label="Stop loss" className="text-red-500" value={<><div>{fmt(plan.stop)}</div><div className="text-[11px] text-gray-500">{plan.stop_rule}</div></>} />
      {(plan.targets || []).map((t) => (
        <PlanRow key={t.label} label={t.label} className="text-emerald-500"
          value={<><div>{fmt(t.price)} <span className="text-gray-500 text-xs">({fmt(t.r, 1)}R)</span></div><div className="text-[11px] text-gray-500">{plan.target_rule}</div></>} />
      ))}
      <PlanRow label="Reward : risk" value={`${fmt(plan.rr, 2)} : 1`} />
      <PlanRow label="Risk per trade" value={<><div>${fmt(plan.risk_amount, 2)}</div><div className="text-[11px] text-gray-500">{plan.sizing}</div></>} />
      <RuleList title="Managing the trade" items={plan.management} />
      <RuleList title="When it is cancelled or skipped" items={plan.invalidation} />
    </Card>
  );
};

const Stat = ({ label, value, className = '' }) => (
  <div>
    <div className="text-[11px] text-gray-500 dark:text-gray-400">{label}</div>
    <div className={`text-sm font-semibold ${className || 'text-gray-900 dark:text-white'}`}>{value}</div>
  </div>
);

/**
 * Live or final position numbers.
 * @param {{position: object}} props Position block.
 * @returns {JSX.Element|null} The position card.
 */
export const PositionPanel = ({ position }) => {
  if (!position) return null;
  const open = position.is_open;
  return (
    <Card title={open ? 'Open position (live)' : 'Result'} icon={ShieldAlert}
      right={<span className={`text-xs px-2 py-0.5 rounded ${open ? 'bg-blue-500/15 text-blue-500' : 'bg-gray-500/15 text-gray-500'}`}>{position.status}</span>}>
      <div className="grid grid-cols-2 gap-3">
        <Stat label={open ? 'Unrealized P/L' : 'Net P/L'} value={money(position.pnl)} className={tone(position.pnl)} />
        <Stat label="In R" value={position.r_now === undefined || position.r_now === null ? '—' : `${Number(position.r_now) >= 0 ? '+' : ''}${fmt(position.r_now, 2)}R`} className={tone(position.r_now)} />
        <Stat label="Entry" value={fmt(position.entry)} />
        <Stat label={open ? 'Price now' : 'Exit price'} value={fmt(position.price_now)} />
        <Stat label="Stop" value={`${fmt(position.stop)}${position.breakeven_moved ? ' (breakeven)' : ''}`} className="text-red-500" />
        <Stat label="Target" value={fmt(position.target)} className="text-emerald-500" />
        {open && <Stat label="To stop" value={`${fmt(position.to_stop_pct, 2)}%`} />}
        {open && <Stat label="To target" value={`${fmt(position.to_target_pct, 2)}%`} />}
        <Stat label="Held" value={position.held} />
        <Stat label="Size" value={position.notional ? `$${fmt(position.notional, 0)}` : fmt(position.quantity)} />
        <Stat label="Fees" value={position.fees === null || position.fees === undefined ? '—' : `$${fmt(position.fees, 2)}`} />
        <Stat label="Funding" value={position.funding === null || position.funding === undefined ? '—' : `$${fmt(position.funding, 2)}`} />
      </div>
      {open && <p className="text-[11px] text-gray-400 mt-3">Live P/L is before exit fees; refreshes every 30 seconds.</p>}
    </Card>
  );
};

const stamp = (iso) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
};

/**
 * Signal-to-exit event list.
 * @param {{events: object[]}} props Timeline events.
 * @returns {JSX.Element} The timeline card.
 */
export const TimelinePanel = ({ events }) => (
  <Card title="Timeline" icon={Clock}>
    <ol className="relative border-l border-gray-200 dark:border-gray-700 ml-1.5">
      {(events || []).map((e) => (
        <li key={`${e.time}-${e.label}`} className="mb-3 ml-4 last:mb-0">
          <span className="absolute -left-1.5 mt-1.5 w-3 h-3 rounded-full bg-indigo-500 border-2 border-white dark:border-gray-800" />
          <div className="text-sm font-medium text-gray-900 dark:text-white">{e.label}</div>
          <div className="text-[11px] text-gray-500">{stamp(e.time)}{e.detail ? ` · ${e.detail}` : ''}</div>
        </li>
      ))}
    </ol>
  </Card>
);

const TagButton = ({ tag, active, onClick }) => (
  <button type="button" onClick={onClick}
    className={`text-xs px-2 py-1 rounded-full border ${active ? 'bg-indigo-600 border-indigo-600 text-white' : 'border-gray-300 dark:border-gray-600 text-gray-600 dark:text-gray-300'}`}>
    {tag}
  </button>
);

const useNote = (url, enabled) => {
  const [note, setNote] = useState({ text: '', tags: [], tag_choices: [] });
  const [status, setStatus] = useState('');
  useEffect(() => {
    if (!enabled) return;
    api.get(url).then((r) => setNote(r.data)).catch(() => setStatus('Could not load your note.'));
  }, [url, enabled]);
  const save = async () => {
    setStatus('Saving…');
    try {
      const r = await api.put(url, { text: note.text, tags: note.tags });
      setNote(r.data);
      setStatus('Saved');
    } catch {
      setStatus('Could not save.');
    }
  };
  return { note, setNote, status, save };
};

/**
 * Personal notes and tags for this signal or trade.
 * @param {{noteUrl: string, isAuthenticated: boolean}} props Endpoint and login state.
 * @returns {JSX.Element} The notes card.
 */
export const NotesPanel = ({ noteUrl, isAuthenticated }) => {
  const { note, setNote, status, save } = useNote(noteUrl, isAuthenticated);
  if (!isAuthenticated) {
    return <Card title="My notes" icon={NotebookPen}><p className="text-sm text-gray-500">Log in to keep notes on this trade.</p></Card>;
  }
  const toggle = (tag) => setNote((n) => ({ ...n, tags: n.tags.includes(tag) ? n.tags.filter((t) => t !== tag) : [...n.tags, tag] }));
  return (
    <Card title="My notes" icon={NotebookPen} right={<span className="text-[11px] text-gray-400">{status}</span>}>
      <div className="flex flex-wrap gap-1.5 mb-2">
        {(note.tag_choices || []).map((t) => <TagButton key={t} tag={t} active={note.tags.includes(t)} onClick={() => toggle(t)} />)}
      </div>
      <textarea value={note.text} onChange={(e) => setNote((n) => ({ ...n, text: e.target.value }))} rows={5}
        placeholder="What did you see? Would you take it again?"
        className="w-full text-sm rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-900 text-gray-900 dark:text-white p-2" />
      <button type="button" onClick={save}
        className="mt-2 flex items-center gap-1.5 bg-indigo-600 hover:bg-indigo-700 text-white px-3 py-1.5 rounded-lg text-sm">
        <Save className="w-4 h-4" />Save note
      </button>
    </Card>
  );
};
