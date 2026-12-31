"""Strategy guide for the 15m day-trade pullback bot."""
from . import common as c


def _config():
    """Active day-trade config as engine and DB objects.

    Returns:
        (DayTradeSignalConfig, DayTradeStrategyConfig).
    """
    from scanner.strategies.daytrade_signal_engine import DayTradeSignalConfig
    from signals.models.daytrade import DayTradeStrategyConfig
    db = DayTradeStrategyConfig.get_active()
    return DayTradeSignalConfig.from_db(db), db


def _trend_items(cfg):
    """Trend and market gate bullets.

    Args:
        cfg: Engine config.

    Returns:
        List of strings.
    """
    gap = cfg.trend_filter_enabled and cfg.trend_min_ema_gap_pct > 0
    price = cfg.trend_filter_enabled and cfg.trend_require_price_above_ema50
    return [
        f'1h trend: EMA{cfg.trend_ema_fast} above EMA{cfg.trend_ema_slow} for longs, below for shorts',
        f'EMA{cfg.trend_ema_fast}/EMA{cfg.trend_ema_slow} gap at least {c.num(cfg.trend_min_ema_gap_pct)}% of price' if gap else '',
        f'Price on the trend side of the 1h EMA{cfg.trend_ema_fast}' if price else '',
        f'Longs only while BTC closes above its {cfg.long_btc_sma_days}-day average' if cfg.long_btc_sma_days > 0 else '',
        f'Swing structure must agree: higher highs and lows for longs, lower for shorts ({cfg.pivot_lookback}-bar pivots)',
        f'Allowed direction: {cfg.allowed_direction.title()}',
    ]


def _filter_items(cfg):
    """Volatility and regime filter bullets.

    Args:
        cfg: Engine config.

    Returns:
        List of strings.
    """
    regime = cfg.regime_filter_enabled and cfg.regime_atr_percentile_min > 0
    return [
        f'15m ATR at least the {c.num(cfg.regime_atr_percentile_min)}th percentile of the last {cfg.regime_atr_percentile_period} bars (skips dead markets)' if regime else '',
        f'15m ATR at most {c.num(cfg.max_entry_atr_pct)}% of price (skips wild candles)' if cfg.max_entry_atr_pct > 0 else '',
        c.funding_item(cfg.funding_filter_enabled),
        _vol_pause_item(cfg),
        'Each signal records a BTC volatility size (0.5x to 1.5x); real size is unchanged',
    ]


def _vol_pause_item(cfg):
    """Volatility pause bullet.

    Args:
        cfg: Engine config.

    Returns:
        String, empty when the pause is off.
    """
    if not cfg.vol_pause_enabled:
        return ''
    return (f'No new entries while BTC\'s 30-day volatility is above '
            f'{c.num(cfg.vol_pause_max_pct)}% a year (vol pause)')


def _entry_items(cfg):
    """Pullback and score bullets.

    Args:
        cfg: Engine config.

    Returns:
        List of strings.
    """
    zone = 'EMA{}/EMA{}{}'.format(cfg.pullback_ema_fast, cfg.pullback_ema_slow, '/VWAP' if cfg.use_vwap else '')
    return [
        f'Pullback: a 15m candle dips into the {zone} zone and closes back with the trend (+{c.num(cfg.weight_pullback)})',
        f'Trend +{c.num(cfg.weight_trend)} and structure +{c.num(cfg.weight_structure)} points',
        f'Volume above {c.num(cfg.volume_multiplier)}x its {cfg.volume_avg_period}-bar average (+{c.num(cfg.weight_volume)})',
        f'MACD histogram turning with the trade (+{c.num(cfg.weight_macd)})',
        f'RSI {cfg.rsi_period} above {c.num(cfg.rsi_threshold)} for longs, below for shorts (+{c.num(cfg.weight_rsi)})',
        f'ADX {cfg.adx_period} at least {c.num(cfg.adx_min)} (+{c.num(cfg.weight_atr)})',
        f'Signal needs {c.num(cfg.min_score)} of {c.num(cfg.max_score)} points and {c.num(cfg.min_confidence * 100)}% confidence',
        'Entry: market order at the close of the signal candle',
    ]


def _exit_items(cfg):
    """Stop, target and expiry bullets.

    Args:
        cfg: Engine config.

    Returns:
        List of strings.
    """
    rr = cfg.tp_percentage / cfg.sl_percentage if cfg.sl_percentage else 0
    return [
        f'Stop loss: fixed {c.num(cfg.sl_percentage)}% from entry',
        f'Take profit: fixed {c.num(cfg.tp_percentage)}% from entry, whole position (about {rr:.1f}R)',
        'No breakeven move or trailing stop',
        'Paper targets are booked at the maker fee (limit-order target)' if cfg.tp_maker_fee else '',
        f'Unused signals expire after {cfg.signal_expiry_hours}h',
    ]


def _risk_items(cfg, db):
    """Sizing and loss-limit bullets.

    Args:
        cfg: Engine config.
        db: DayTradeStrategyConfig.

    Returns:
        List of strings.
    """
    notional = float(db.margin_per_trade) * db.leverage
    risk = notional * cfg.sl_percentage / 100
    return [
        f'${notional:,.0f} position per trade (${float(db.margin_per_trade):,.0f} margin x {db.leverage}x), about ${risk:,.0f} lost at the stop',
        f'At most {db.max_open_same_direction or "unlimited"} open trades in one direction',
        f'One signal per coin every {db.signal_cooldown_minutes} minutes',
        f'New trades pause {db.pause_hours}h after {db.pause_after_losses} losses in a row' if db.pause_after_losses else '',
        'Paper trading only',
    ]


def _universe(db):
    """Text naming the coins the bot scans.

    Args:
        db: DayTradeStrategyConfig.

    Returns:
        String.
    """
    symbols = [s for s in db.symbols or [] if s != '*']
    extra = f' plus the top {db.universe_top_n} coins by volume' if '*' in (db.symbols or []) else ''
    return f'{len(symbols)} coins: {", ".join(symbols)}{extra}'


def _config_groups(db):
    """Config table groups.

    Args:
        db: DayTradeStrategyConfig.

    Returns:
        List of group dicts.
    """
    objs = [db]
    return [
        c.group('Universe', objs, [
            ('symbols', 'Coins', 'list'), ('universe_top_n', 'Top-N when using *'),
            ('signal_cooldown_minutes', 'Cooldown per coin', 'plain', ' min'), ('allowed_direction', 'Direction'),
        ]),
        c.group('Trend', objs, [
            ('trend_ema_fast', 'Trend EMA fast'), ('trend_ema_slow', 'Trend EMA slow'),
            ('trend_filter_enabled', 'Trend filter', 'bool'), ('trend_min_ema_gap_pct', 'Min EMA gap', 'pct'),
            ('trend_require_price_above_ema50', 'Price beyond EMA50', 'bool'),
            ('long_btc_sma_days', 'BTC gate SMA (days)'),
        ]),
        c.group('Entry', objs, [
            ('pivot_lookback', 'Pivot lookback'), ('pullback_ema_fast', 'Pullback EMA fast'),
            ('pullback_ema_slow', 'Pullback EMA slow'), ('use_vwap', 'Use VWAP', 'bool'),
            ('rsi_period', 'RSI period'), ('rsi_threshold', 'RSI threshold'),
            ('volume_multiplier', 'Volume multiplier', 'x'), ('volume_avg_period', 'Volume average bars'),
            ('adx_min', 'ADX minimum'), ('min_score', 'Min score'), ('min_confidence', 'Min confidence'),
            ('max_entry_atr_pct', 'Max ATR % of price', 'pct'),
            ('regime_filter_enabled', 'Regime filter', 'bool'),
            ('regime_atr_percentile_min', 'Min ATR percentile'),
            ('funding_filter_enabled', 'Funding filter enforced', 'bool'),
        ]),
        c.group('Score weights', objs, [
            ('weight_trend', 'Trend'), ('weight_structure', 'Structure'), ('weight_pullback', 'Pullback'),
            ('weight_volume', 'Volume'), ('weight_macd', 'MACD'), ('weight_rsi', 'RSI'), ('weight_atr', 'ADX'),
        ]),
        c.group('Exits and risk', objs, [
            ('sl_percentage', 'Stop loss', 'pct'), ('tp_percentage', 'Take profit', 'pct'),
            ('margin_per_trade', 'Margin per trade', 'usd'), ('leverage', 'Leverage', 'x'),
            ('max_open_same_direction', 'Max open per direction'),
            ('pause_after_losses', 'Pause after losses'), ('pause_hours', 'Pause length', 'plain', 'h'),
            ('vol_pause_enabled', 'Volatility pause', 'bool'),
            ('vol_pause_max_pct', 'Volatility pause above', 'pct'),
            ('tp_maker_fee', 'Maker fee on targets', 'bool'),
        ]),
    ]


def guide():
    """Strategy guide for the day-trade bot.

    Returns:
        Guide dict.
    """
    cfg, db = _config()
    return {
        'bot': 'daytrade', 'title': 'Day Trading Bot', 'timeframe': '15m entries · 1h trend',
        'market': 'Binance USDT-M futures', 'mode': 'Paper', 'enabled': db.is_active,
        'summary': ('Trades 15m pullbacks in the direction of the 1h trend. A signal fires when price dips into '
                    'the moving-average zone, closes back with the trend and enough confirmations line up.'),
        'universe': _universe(db),
        'schedule': ['Scans every 15 minutes (:01, :16, :31, :46 UTC)', 'Opens and manages paper trades every minute'],
        'links': {'signals': '/daytrade-signals', 'performance': '/daytrade-performance'},
        'sections': [
            c.section('Trend and market gates', 'trend', _trend_items(cfg) + _filter_items(cfg)),
            c.section('Entry', 'entry', _entry_items(cfg)),
            c.section('Exit', 'exit', _exit_items(cfg)),
            c.section('Risk and limits', 'risk', _risk_items(cfg, db)),
        ],
        'config': {'columns': ['Value'], 'groups': _config_groups(db)},
    }
