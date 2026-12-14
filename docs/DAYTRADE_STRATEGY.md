# Crypto Day-Trade Strategy

Plain-language guide to the day-trade bot as configured in December
2026 (PRs #106 to #111). Engine:
`backend/scanner/strategies/daytrade_signal_engine.py`.

## The idea

Trade with the 1-hour trend, enter on a 15-minute setup that confirms
it, and aim for a 6% move while risking 2.5%.

It is a trend-following strategy. It expects to lose about two trades
in three and makes its money because winners are 2.4 times bigger than
losers.

## Step by step (every 15 minutes, 10 coins)

Coins: DOT, SEI, AVAX, SOL, DOGE, ARB, BTC, WLD, ETH, BNB.

### 1. Trend (1h chart)

- EMA50 above EMA200: uptrend, longs only on that coin.
- EMA50 below EMA200: downtrend, shorts only.
- The trend must be clear: the EMA gap is at least 0.5% and price is
  on the trend side of the EMA50.

### 2. Market gate for longs

Longs are allowed only while BTC's daily close is above its 50-day
average. In a weak crypto market only shorts are taken.

### 3. Volatility (15m chart)

- The coin must be moving: ATR percentile at least 30 over the last
  100 candles.
- The coin must not be too wild: ATR at most 1% of price (PR #109).

### 4. Structure (15m)

Higher highs and higher lows for a long, lower highs and lower lows
for a short (swing pivots, lookback 5).

### 5. Score (15m)

Trend and structure give a base of 6 points. Extra confirmations:

| Confirmation | Points |
|---|---|
| Pullback into the EMA20 / EMA50 / VWAP zone | +2 |
| Volume above 1.3x the 20-bar average | +2 |
| MACD histogram turning in the trade direction | +1.5 |
| RSI on the trend side of 50 | +1 |
| ADX at least 20 | +1 |

The maximum is 13.5. A signal needs a score of at least 8.5 and a
confidence (score / max) of at least 0.70, so in practice about 9.5
points: two or three extra confirmations.

A liquidity sweep on the signal candle is recorded but not scored.

### 6. Entry and exits

- Entry at the 15m close.
- Stop-loss 2.5%, take-profit 6%, fixed (2.4:1).
- No trailing stop, break-even move or partial exits; all were tested
  and made results worse.
- Paper size: $100 margin x 10x = $1,000 position.

## Guardrails

| Rule | Why |
|---|---|
| One active signal per coin, expires after 6 hours | No duplicates |
| No new trade on a coin with an open trade; 60-minute cooldown after a close | No revenge trades |
| At most 6 open trades in one direction | Coins move together |
| Pause 48h after 8 losses in a row (PR #111) | Max drawdown $2,217 to $1,291 |
| 2 losses in a day tags later trades as skipped for live | Daily breaker |

## Live trading (master switch currently off)

- Live orders only inside configured Day-Trade Sessions, at most 2
  trades per session and 1 per scan.
- Trades tagged by the daily breaker or the streak pause stay paper.
- Every live order is recorded before it is sent (PR #110).

## Backtest

Realistic replay, Oct 2023 to Nov 2026, $1,000 per trade. Fills at the
next 1m open, gap-aware stops, 0.04% fee and 0.02% slippage per side,
0.01% funding per 8h.

| Metric | Value |
|---|---|
| Win rate | 34.4% (break-even about 31%) |
| Average win / loss | +$58 / -$26 |
| Profit per trade | +$2.74 |
| Total | +$7,831 over 38 months |
| Trades | about 75 per month |
| Median hold | about 15 hours |
| Max drawdown | $1,291 |
| Losing months | 14 of 38 |
| Longest losing streak | 23 |

## What it feels like

- Most trades lose, often 5 to 10 in a row. That is normal.
- One winner pays for about two losers; a hot week makes the month.
- Do not close trades by hand or move stops. Every loser-cutting test
  (tighter stops, time stops, close-if-losing) did worse.

## Ideas tested and rejected

- Market filters: breadth, BTC 4h move, relative strength vs BTC.
- Predicting losing months from prior months or BTC volatility.
- Loser cuts: 1.5/2.0/3.0% stops, 4h/8h/24h close-if-losing, hard time
  stops.
- Drawdown controls other than the streak pause: daily loss limits,
  drawdown sizing, lower direction caps.
- Scalping on 5m (no gross edge) and standalone liquidity sweeps.
