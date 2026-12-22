"""Strategy guide for the daily stock fair-value-gap bots (A and B)."""
from . import common as c

LEVEL_TEXT = {'BOTTOM': 'gap bottom', 'MID': 'gap middle', 'TOP': 'gap top'}


def _stop_text(config):
    """Stop rule of one variant.

    Args:
        config: StockFvgConfig.

    Returns:
        String.
    """
    if config.stop_mode == 'ATR':
        return f'{c.num(config.stop_atr)} ATR below the fill'
    return f'{c.num(config.stop_pct)}% below the fill'


def _plan_line(config):
    """One-line trade plan of a variant.

    Args:
        config: StockFvgConfig.

    Returns:
        String.
    """
    level = LEVEL_TEXT.get(config.entry_level, config.entry_level.lower())
    return (f'Bot {config.name}: buy limit at the {level}, valid {config.order_valid_days} sessions; '
            f'stop {_stop_text(config)}; target {c.num(config.rr)}R')


def _setup_items(first):
    """Gap and trend rule bullets.

    Args:
        first: Any variant (the setup rules are shared).

    Returns:
        List of strings.
    """
    spy = ('Market filter: new orders only while SPY is above its 200-day average'
           if first.market_filter else 'Market filter (SPY above its 200-day average) is off')
    return [
        'Bullish fair value gap on the last finished session: today\'s low is above the high of two sessions ago',
        f'Gap at least {c.num(first.min_gap_atr)} ATR(14) tall',
        f'Stock closes above its {first.trend_sma_days}-day average',
        spy,
        'Longs only; bigger gaps (in ATR) get orders first',
    ]


def _exit_items(first):
    """Trade management bullets.

    Args:
        first: Any variant (management rules are shared).

    Returns:
        List of strings.
    """
    return [
        f'Stop moves to entry once price is up {c.num(first.breakeven_r)}R' if first.breakeven_r else 'No breakeven move',
        f'Time exit after {first.max_hold_days} sessions',
        'Stop wins if stop and target hit in the same minute',
        'Fills and exits are checked every 5 minutes on 1m perp candles',
    ]


def _risk_items(first):
    """Sizing bullets.

    Args:
        first: Any variant.

    Returns:
        List of strings.
    """
    risk = float(first.account_equity) * first.risk_per_trade_pct / 100
    return [
        f'{c.num(first.risk_per_trade_pct)}% of equity risked per trade (${risk:,.0f} on ${float(first.account_equity):,.0f}), {first.leverage}x leverage',
        f'At most {first.max_positions} open trades per bot',
        'Each bot has its own paper account, so A and B can be compared',
        'Fees, slippage and funding are taken out of P/L; paper trading only',
    ]


def _config_groups(configs):
    """Config table groups, one column per variant.

    Args:
        configs: StockFvgConfig rows.

    Returns:
        List of group dicts.
    """
    return [
        c.group('Setup', configs, [
            ('enabled', 'Enabled', 'bool'), ('tickers', 'Stocks', 'perps'),
            ('min_gap_atr', 'Min gap (ATR)'), ('trend_sma_days', 'Trend SMA (days)'),
            ('market_filter', 'SPY market filter', 'bool'),
        ]),
        c.group('Order', configs, [
            ('entry_level', 'Limit level'), ('order_valid_days', 'Order valid (sessions)'),
        ]),
        c.group('Exits', configs, [
            ('stop_mode', 'Stop mode'), ('stop_pct', 'Stop (PCT mode)', 'pct'),
            ('stop_atr', 'Stop (ATR mode)', 'plain', ' ATR'), ('rr', 'Target', 'r'),
            ('breakeven_r', 'Breakeven at', 'r'), ('max_hold_days', 'Max hold (sessions)'),
        ]),
        c.group('Risk and costs', configs, [
            ('account_equity', 'Paper equity', 'usd'), ('risk_per_trade_pct', 'Risk per trade', 'pct'),
            ('leverage', 'Leverage', 'x'), ('max_positions', 'Max positions'),
            ('taker_fee', 'Taker fee', 'rate'), ('maker_fee', 'Maker fee', 'rate'),
            ('slippage_rate', 'Slippage', 'rate'), ('funding_rate_8h', 'Funding per 8h', 'rate'),
        ]),
    ]


def guide():
    """Strategy guide for the stock FVG bots.

    Returns:
        Guide dict.
    """
    from signals.models.stock_fvg import StockFvgConfig
    configs = StockFvgConfig.ensure_variants()
    first = configs[0]
    universe = (f'{len(first.tickers)} stocks: {", ".join(first.tickers)}' if first.tickers
                else 'Every US stock with a Binance perp (about 215)')
    return {
        'bot': 'stock-fvg', 'title': 'Stock FVG Bots (A and B)', 'timeframe': 'Daily',
        'market': 'US stocks via Binance stock perps', 'mode': 'Paper',
        'enabled': any(cfg.enabled for cfg in configs),
        'summary': ('Finds bullish fair value gaps on daily candles in uptrending stocks and rests a buy limit '
                    'inside the gap, betting price dips back into it before continuing up. Two bots run the '
                    'same signals with different orders and exits.'),
        'universe': universe,
        'schedule': ['Checks hourly at :25 and acts once per finished US session (Scan now on the Signals page)',
                     'Fills and exits are checked every 5 minutes'],
        'links': {'signals': '/stock-fvg-signals', 'performance': '/stock-fvg-performance/A'},
        'sections': [
            c.section('Setup', 'trend', _setup_items(first)),
            c.section('Entry and targets', 'entry', [_plan_line(cfg) for cfg in configs]),
            c.section('Trade management', 'exit', _exit_items(first)),
            c.section('Risk and limits', 'risk', _risk_items(first)),
        ],
        'config': {'columns': [f'Bot {cfg.name}' for cfg in configs], 'groups': _config_groups(configs)},
    }
