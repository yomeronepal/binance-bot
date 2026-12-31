"""Fixed-margin position sizing shared by the paper bots.

Every bot sizes a new position the way Day Trading does: the margin
per trade times the leverage is the notional, and the quantity is the
notional divided by the entry price.
"""
from decimal import Decimal

CENT = Decimal('0.01')


def fixed_margin_size(config, entry, stop=None):
    """Size one position from the config's margin and leverage.

    Args:
        config: Any bot config with ``margin_per_trade`` and
            ``leverage``.
        entry: Entry price (Decimal).
        stop: Stop price (Decimal), or None when the bot has no stop.

    Returns:
        Dict with quantity, notional, margin and risk (the loss at
        the stop, zero without a stop), or None for a non-positive
        entry or a zero stop distance.
    """
    entry = Decimal(str(entry))
    if entry <= 0:
        return None
    distance = abs(entry - Decimal(str(stop))) if stop is not None else Decimal('0')
    if stop is not None and distance <= 0:
        return None
    margin = Decimal(str(config.margin_per_trade))
    notional = margin * Decimal(max(int(config.leverage), 1))
    quantity = notional / entry
    return {
        'quantity': quantity,
        'notional': notional.quantize(CENT),
        'margin': margin.quantize(CENT),
        'risk': (quantity * distance).quantize(CENT),
    }


def sizing_label(config):
    """One-line description of the sizing for guides and journals.

    Args:
        config: Bot config with ``margin_per_trade`` and ``leverage``.

    Returns:
        Text such as '$100 margin × 10x = $1,000 position'.
    """
    margin = float(config.margin_per_trade)
    lev = int(config.leverage)
    return f'${margin:,.0f} margin × {lev}x = ${margin * lev:,.0f} position'


def planned_risk(config, entry, stop):
    """Dollar loss at the stop for a planned position.

    Args:
        config: Bot config with ``margin_per_trade`` and ``leverage``.
        entry: Planned entry price (float).
        stop: Planned stop price (float).

    Returns:
        Float loss at the stop, or None without a valid entry.
    """
    if not entry or stop is None:
        return None
    notional = float(config.margin_per_trade) * int(config.leverage)
    return notional * abs(entry - stop) / entry
