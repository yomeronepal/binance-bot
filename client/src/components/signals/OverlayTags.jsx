const FUNDING_STYLE = {
  pass: 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400',
  skip: 'bg-amber-500/15 text-amber-600 dark:text-amber-400',
  unknown: 'bg-gray-400/15 text-gray-500 dark:text-gray-400',
};

/**
 * Funding and volatility-size tags recorded when the signal fired.
 * @param {object} props Component props.
 * @param {object} props.meta Signal meta from the API.
 * @returns {JSX.Element|null} Tag row, or nothing for older signals.
 */
const OverlayTags = ({ meta }) => {
  if (!meta || !meta.funding_rule) return null;
  const funding = meta.funding_3d_pct;
  const fundingText = funding === null || funding === undefined ? 'n/a' : `${funding.toFixed(4)}%`;
  const ruleText = meta.funding_rule === 'skip' ? (meta.funding_enforced ? 'skipped' : 'would skip') : meta.funding_rule;
  return (
    <div className="flex flex-wrap gap-1.5 text-[10px]">
      <span
        className={`px-1.5 py-0.5 rounded font-medium ${FUNDING_STYLE[meta.funding_rule] || FUNDING_STYLE.unknown}`}
        title="3-day average funding per 8h; the funding filter skips crowded sides"
      >
        Funding {fundingText} · {ruleText}
      </span>
      {meta.vol_size_mult ? (
        <span
          className="px-1.5 py-0.5 rounded font-medium bg-indigo-500/15 text-indigo-600 dark:text-indigo-400"
          title="Size the BTC volatility rule would use (recorded only, real size unchanged)"
        >
          Vol size {meta.vol_size_mult.toFixed(2)}x
        </span>
      ) : null}
    </div>
  );
};

export default OverlayTags;
