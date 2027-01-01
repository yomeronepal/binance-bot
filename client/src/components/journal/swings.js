export const SWING_LOOKBACK = 5;

const UP = '#16a34a';
const DOWN = '#dc2626';

/**
 * Is candle i a confirmed swing point, matching the day-trade engine:
 * the extreme of the window of `lookback` candles on each side, and
 * the first candle in that window to reach it.
 * @param {number[]} values Highs or lows.
 * @param {number} i Candle index.
 * @param {number} lookback Candles required on each side.
 * @param {boolean} findHigh True for swing highs, false for lows.
 * @returns {boolean} True when candle i is a swing point.
 */
const isSwing = (values, i, lookback, findHigh) => {
  const window = values.slice(i - lookback, i + lookback + 1);
  const extreme = findHigh ? Math.max(...window) : Math.min(...window);
  return values[i] === extreme && window.indexOf(extreme) === lookback;
};

/**
 * Indices of confirmed swing highs or lows.
 * @param {number[]} values Highs or lows.
 * @param {number} lookback Candles required on each side.
 * @param {boolean} findHigh True for highs, false for lows.
 * @returns {number[]} Candle indices in time order.
 */
const swingIndices = (values, lookback, findHigh) => {
  const out = [];
  for (let i = lookback; i < values.length - lookback; i += 1) {
    if (isSwing(values, i, lookback, findHigh)) out.push(i);
  }
  return out;
};

/**
 * Label each swing against the previous swing of the same kind.
 * @param {number[]} values Highs or lows.
 * @param {number[]} indices Swing indices.
 * @param {boolean} isHigh True for highs.
 * @returns {{index: number, label: string}[]} HH/LH or HL/LL labels;
 *   the first swing and equal swings are left out.
 */
const labelSwings = (values, indices, isHigh) => indices.slice(1).flatMap((idx, k) => {
  const prev = values[indices[k]];
  if (values[idx] === prev) return [];
  const higher = values[idx] > prev;
  const label = isHigh ? (higher ? 'HH' : 'LH') : (higher ? 'HL' : 'LL');
  return [{ index: idx, label }];
});

/**
 * Chart markers for higher/lower highs and lows.
 * @param {{time: number, high: number, low: number}[]} candles Candles.
 * @param {number} lookback Candles required on each side of a swing.
 * @returns {object[]} lightweight-charts markers, highs above the bar
 *   and lows below, green for HH/HL and red for LH/LL.
 */
export const swingMarkers = (candles, lookback = SWING_LOOKBACK) => {
  const highs = candles.map((c) => c.high);
  const lows = candles.map((c) => c.low);
  const marker = (isHigh) => ({ index, label }) => ({
    time: candles[index].time,
    position: isHigh ? 'aboveBar' : 'belowBar',
    shape: 'circle',
    size: 0.4,
    color: label === 'HH' || label === 'HL' ? UP : DOWN,
    text: label,
  });
  return [
    ...labelSwings(highs, swingIndices(highs, lookback, true), true).map(marker(true)),
    ...labelSwings(lows, swingIndices(lows, lookback, false), false).map(marker(false)),
  ];
};

/**
 * Structure read of the last two swing highs and lows, as the engine
 * does it.
 * @param {{high: number, low: number}[]} candles Candles.
 * @param {number} lookback Candles required on each side.
 * @returns {string} 'Bullish (HH + HL)', 'Bearish (LH + LL)' or 'Mixed'.
 */
export const structureOf = (candles, lookback = SWING_LOOKBACK) => {
  const highs = candles.map((c) => c.high);
  const lows = candles.map((c) => c.low);
  const h = swingIndices(highs, lookback, true);
  const l = swingIndices(lows, lookback, false);
  if (h.length < 2 || l.length < 2) return 'Mixed';
  const upHigh = highs[h[h.length - 1]] > highs[h[h.length - 2]];
  const upLow = lows[l[l.length - 1]] > lows[l[l.length - 2]];
  if (upHigh && upLow) return 'Bullish (HH + HL)';
  const downHigh = highs[h[h.length - 1]] < highs[h[h.length - 2]];
  const downLow = lows[l[l.length - 1]] < lows[l[l.length - 2]];
  if (downHigh && downLow) return 'Bearish (LH + LL)';
  return 'Mixed';
};
