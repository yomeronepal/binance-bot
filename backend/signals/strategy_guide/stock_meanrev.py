"""Strategy guide for the daily stock RSI(2) mean-reversion bot."""
from . import common as c


def _entry_items(config):
    """Entry rule bullets.

    Args:
        config: StockMeanRevConfig.

    Returns:
        List of strings.
    """
    ibs = config.max_ibs and config.max_ibs > 0
    return [
        f'Uptrend: the daily close is above its {config.trend_sma_days}-day average',
        f'Deep dip: RSI({config.rsi_period}) below {c.num(config.rsi_entry)}',
        f'Weak close: the close sits in the bottom {c.num(config.max_ibs * 100)}% of the day\'s range' if ibs else '',
        'Longs only; the deepest dips (lowest RSI) are taken first',
        'Entry: market order at the Binance stock perp price after the US session closes',
    ]


def _exit_items(config):
    """Exit rule bullets.

    Args:
        config: StockMeanRevConfig.

    Returns:
        List of strings.
    """
    return [
        f'Exit when the daily close is above its {config.exit_sma_days}-day average (the bounce)',
        f'Time exit after {config.max_hold_days} sessions',
        'No fixed stop loss or target; exits are checked once per session',
    ]


def _risk_items(config):
    """Sizing bullets.

    Args:
        config: StockMeanRevConfig.

    Returns:
        List of strings.
    """
    slot = float(config.account_equity) / max(config.max_positions, 1)
    return [
        f'At most {config.max_positions} open positions',
        f'Each position is equity / {config.max_positions} (${slot:,.0f} at the starting equity), {config.leverage}x leverage',
        'Fees, slippage and the funding Binance charges are taken out of P/L',
        'Paper trading only',
    ]


def _config_groups(config):
    """Config table groups.

    Args:
        config: StockMeanRevConfig.

    Returns:
        List of group dicts.
    """
    objs = [config]
    return [
        c.group('Universe', objs, [('tickers', 'Stocks', 'list')]),
        c.group('Entry', objs, [
            ('trend_sma_days', 'Trend SMA (days)'), ('rsi_period', 'RSI period'),
            ('rsi_entry', 'RSI below'), ('max_ibs', 'Max close position in range'),
        ]),
        c.group('Exit', objs, [('exit_sma_days', 'Exit SMA (days)'), ('max_hold_days', 'Max hold (sessions)')]),
        c.group('Risk and costs', objs, [
            ('max_positions', 'Max positions'), ('account_equity', 'Paper equity', 'usd'),
            ('leverage', 'Leverage', 'x'), ('fee_rate', 'Fee', 'rate'), ('slippage_rate', 'Slippage', 'rate'),
        ]),
    ]


def guide():
    """Strategy guide for the stock RSI(2) bot.

    Returns:
        Guide dict.
    """
    from signals.models.stock_meanrev import StockMeanRevConfig
    config = StockMeanRevConfig.get_active()
    tickers = config.scan_tickers()
    return {
        'bot': 'stock-meanrev', 'title': 'Stock RSI(2) Bot', 'timeframe': 'Daily',
        'market': 'US stocks via Binance stock perps', 'mode': 'Paper', 'enabled': config.enabled,
        'summary': ('Buys short, sharp dips in stocks that are still in a long-term uptrend and sells into the '
                    'bounce a few days later.'),
        'universe': f'{len(tickers)} stocks: {", ".join(tickers)}',
        'schedule': ['Checks hourly at :20 and acts once per finished US session',
                     'A missed session is picked up when the host is back on'],
        'links': {'performance': '/stock-meanrev-performance'},
        'sections': [
            c.section('Entry', 'entry', _entry_items(config)),
            c.section('Exit', 'exit', _exit_items(config)),
            c.section('Risk and limits', 'risk', _risk_items(config)),
        ],
        'config': {'columns': ['Value'], 'groups': _config_groups(config)},
    }
