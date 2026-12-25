"""Strategy guide for the 15m breakout-retest bot."""
from . import common as c


def _setup_items(p):
    """Trend, breakout, retest and confirmation bullets.

    Args:
        p: BreakoutParams.

    Returns:
        List of strings.
    """
    return [
        '1h trend: up when close and EMA50 are above EMA200, down when both are below; no trades when mixed',
        f'Breakout: a 15m candle with volume above its 20-bar average closes beyond the prior {p.lookback}-bar high (uptrend) or low (downtrend)',
        'Longs only while BTC closes above its 50-day average' if p.btc_gate_longs else '',
        f'Retest: within {p.retest_bars} bars price returns to within {c.num(p.touch_atr)} ATR of the broken level',
        f'Setup fails if a candle closes {c.num(p.fail_atr)} ATR back through the level',
        'Confirmation: a candle in the trade direction closes back beyond the level while the trend still agrees',
    ]


def _entry_items(p):
    """Order placement bullets.

    Args:
        p: BreakoutParams.

    Returns:
        List of strings.
    """
    return [
        'Entry: stop order just past the confirmation candle (its high for longs, low for shorts)',
        f'The order is valid for {p.entry_bars} bars, then cancelled',
        f'Skipped when the trigger sits more than {c.num(p.max_extension_atr)} ATR from the level',
        'Fills are checked on 1m candles; a gap through the trigger fills at the open',
    ]


def _overlay_items(config):
    """Funding and volatility tag bullets.

    Args:
        config: BreakoutRetestConfig.

    Returns:
        List of strings.
    """
    return [
        c.funding_item(config.funding_filter_enabled),
        'Each setup records a BTC volatility size (0.5x to 1.5x); real size is unchanged',
    ]


def _exit_items(p, config):
    """Stop, target and time exit bullets.

    Args:
        p: BreakoutParams.
        config: BreakoutRetestConfig.

    Returns:
        List of strings.
    """
    return [
        f'Stop: {c.num(p.buffer_atr)} ATR past the retest swing, widened to at least {c.num(p.min_stop_pct)}% from the fill',
        f'Target: {c.num(p.rr)}R as a resting limit order',
        f'Time exit after {config.max_hold_hours}h ({config.max_hold_hours / 24:g} days)',
        'If stop and target hit in the same minute, the stop counts; no breakeven move',
    ]


def _risk_items(config):
    """Sizing and loss-limit bullets.

    Args:
        config: BreakoutRetestConfig.

    Returns:
        List of strings.
    """
    risk = float(config.account_equity) * config.risk_per_trade_pct / 100
    return [
        f'{c.num(config.risk_per_trade_pct)}% of equity risked per trade (${risk:,.0f} on ${float(config.account_equity):,.0f}), {config.leverage}x leverage',
        'One trade per coin at a time',
        *_overlay_items(config),
        f'No new entries after {config.daily_stop_losses} losses in a row or {c.num(config.daily_stop_r)}R lost in a UTC day',
        'Fees, slippage and funding are taken out of P/L',
        'Paper trading only',
    ]


def _config_groups(config):
    """Config table groups.

    Args:
        config: BreakoutRetestConfig.

    Returns:
        List of group dicts.
    """
    objs = [config]
    return [
        c.group('Setup', objs, [
            ('symbols', 'Coins', 'list'), ('lookback', 'Range bars'), ('retest_bars', 'Retest window (bars)'),
            ('entry_bars', 'Order valid (bars)'), ('btc_gate_longs', 'BTC gate for longs', 'bool'),
        ]),
        c.group('Exits', objs, [
            ('min_stop_pct', 'Min stop distance', 'pct'), ('rr', 'Target', 'r'),
            ('max_hold_hours', 'Max hold', 'plain', 'h'),
        ]),
        c.group('Risk', objs, [
            ('account_equity', 'Paper equity', 'usd'), ('risk_per_trade_pct', 'Risk per trade', 'pct'),
            ('leverage', 'Leverage', 'x'), ('daily_stop_r', 'Daily stop (R)'),
            ('daily_stop_losses', 'Daily stop (losses in a row)'),
            ('funding_filter_enabled', 'Funding filter enforced', 'bool'),
        ]),
        c.group('Costs', objs, [
            ('taker_fee', 'Taker fee', 'rate'), ('maker_fee', 'Maker fee', 'rate'),
            ('slippage_rate', 'Slippage', 'rate'), ('funding_rate_8h', 'Funding per 8h', 'rate'),
        ]),
    ]


def guide():
    """Strategy guide for the breakout-retest bot.

    Returns:
        Guide dict.
    """
    from scanner.tasks.breakout_retest_scanner import params_for
    from signals.models.breakout_retest import BreakoutRetestConfig
    config = BreakoutRetestConfig.get_active()
    p = params_for(config)
    symbols = config.scan_symbols()
    return {
        'bot': 'breakout', 'title': 'Breakout Retest Bot', 'timeframe': '15m entries · 1h trend',
        'market': 'Binance USDT-M futures', 'mode': 'Paper', 'enabled': config.enabled,
        'summary': ('Waits for a volume breakout of a 15m range in the direction of the 1h trend, then for price '
                    'to come back and hold the broken level before entering on a stop order.'),
        'universe': f'{len(symbols)} coins: {", ".join(symbols)}',
        'schedule': ['Scans after each 15m close (:01, :16, :31, :46 UTC)', 'Fills and manages trades every minute'],
        'links': {'signals': '/breakout-retest-signals', 'performance': '/breakout-retest-performance'},
        'sections': [
            c.section('Setup', 'trend', _setup_items(p)),
            c.section('Entry', 'entry', _entry_items(p)),
            c.section('Exit', 'exit', _exit_items(p, config)),
            c.section('Risk and limits', 'risk', _risk_items(config)),
        ],
        'config': {'columns': ['Value'], 'groups': _config_groups(config)},
    }
