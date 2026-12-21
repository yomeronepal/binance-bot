"""Building blocks shared by the journal adapters."""
import pandas as pd

from .market import epoch, line, live_price, now_utc, utc

GREEN, RED, BLUE, AMBER, GRAY, PURPLE = '#22c55e', '#ef4444', '#3b82f6', '#f59e0b', '#9ca3af', '#a855f7'


class JournalNotFound(Exception):
    """Raised when the requested signal or trade does not exist."""


def num(value):
    """Float of a Decimal/None value.

    Args:
        value: Number-like or None.

    Returns:
        Float or None.
    """
    return None if value is None else float(value)


def fmt(value, digits=None):
    """Price text with sensible precision.

    Args:
        value: Number.
        digits: Optional fixed decimals.

    Returns:
        Formatted string.
    """
    if value is None:
        return '—'
    value = float(value)
    if digits is None:
        digits = 2 if abs(value) >= 10 else 4 if abs(value) >= 0.1 else 6
    return f'{value:,.{digits}f}'


def reason(label, passed, value, rule, kind='gate'):
    """One row of the "why this signal fired" checklist.

    Args:
        label: Condition name.
        passed: True, False or None (information only).
        value: What the bot measured.
        rule: The rule it was compared with.
        kind: 'gate' (must pass), 'score' (adds points) or 'info'.

    Returns:
        Reason dict.
    """
    return {'label': label, 'passed': passed, 'value': value, 'rule': rule, 'kind': kind}


def level(price, label, color, dashed=False):
    """Horizontal price line on the chart.

    Args:
        price: Price.
        label: Axis label.
        color: CSS colour.
        dashed: Dashed line style.

    Returns:
        Level dict, or None when the price is missing.
    """
    if price is None:
        return None
    return {'price': float(price), 'label': label, 'color': color, 'dashed': dashed}


def marker(when, label, color, side, shape):
    """Chart marker on the bar containing ``when``.

    Args:
        when: Time of the event.
        label: Marker text.
        color: CSS colour.
        side: 'aboveBar' or 'belowBar'.
        shape: 'arrowUp', 'arrowDown', 'circle' or 'square'.

    Returns:
        Marker dict, or None without a time.
    """
    if when is None:
        return None
    return {'time': epoch(when), 'text': label, 'color': color, 'position': side, 'shape': shape}


def entry_marker(when, direction, label='Entry'):
    """Arrow on the fill bar pointing in the trade direction.

    Args:
        when: Fill time.
        direction: 'LONG' or 'SHORT'.
        label: Marker text.

    Returns:
        Marker dict.
    """
    if direction == 'LONG':
        return marker(when, label, BLUE, 'belowBar', 'arrowUp')
    return marker(when, label, BLUE, 'aboveBar', 'arrowDown')


def exit_marker(when, status, pnl):
    """Exit marker coloured by the result.

    Args:
        when: Exit time.
        status: Trade status text.
        pnl: Net P/L.

    Returns:
        Marker dict or None.
    """
    color = GREEN if (pnl or 0) > 0 else RED
    return marker(when, f'Exit {status.replace("CLOSED_", "")}', color, 'aboveBar', 'circle')


def event(when, label, detail=''):
    """Timeline entry.

    Args:
        when: Time of the event (skipped when None).
        label: Event title.
        detail: Extra text.

    Returns:
        Event dict or None.
    """
    if when is None:
        return None
    return {'time': utc(when).isoformat(), 'label': label, 'detail': detail}


def compact(items):
    """Drop None entries.

    Args:
        items: Iterable.

    Returns:
        List without None.
    """
    return [i for i in items if i is not None]


def signed_move(direction, entry, price):
    """Favourable price move as a fraction of entry.

    Args:
        direction: 'LONG' or 'SHORT'.
        entry: Entry price.
        price: Current price.

    Returns:
        Fraction (positive = in profit).
    """
    side = 1 if direction == 'LONG' else -1
    return side * (price - entry) / entry


def held_text(start, end):
    """Human duration between two times.

    Args:
        start: Start time.
        end: End time.

    Returns:
        Text like '2d 4h' or '35m'.
    """
    minutes = int((utc(end) - utc(start)).total_seconds() // 60)
    days, rest = divmod(minutes, 1440)
    hours, mins = divmod(rest, 60)
    if days:
        return f'{days}d {hours}h'
    return f'{hours}h {mins}m' if hours else f'{mins}m'


def position_block(t):
    """Live or final position numbers in a common shape.

    Args:
        t: Dict with direction, symbol, entry, stop, target, risk_amount,
            quantity, entry_time, exit_price, exit_time, status,
            profit_loss, fees, funding and optionally initial_stop.

    Returns:
        Position dict with P/L in $ and R and distances to the levels.
    """
    is_open = t['exit_time'] is None
    price = live_price(t['symbol']) if is_open else t['exit_price']
    block = dict(t, is_open=is_open, price_now=price,
                 held=held_text(t['entry_time'], t['exit_time'] or now_utc()))
    if price is None or not t['entry']:
        return block
    return dict(block, **_pnl_fields(t, price, is_open))


def _pnl_fields(t, price, is_open):
    """P/L and level distances at ``price``.

    Args:
        t: Position input (see ``position_block``).
        price: Mark or exit price.
        is_open: Whether the trade is still open.

    Returns:
        Dict of computed fields.
    """
    move = signed_move(t['direction'], t['entry'], price)
    risk_frac = abs(t['entry'] - (t.get('initial_stop') or t['stop'])) / t['entry']
    gross = move * t['entry'] * (t['quantity'] or 0)
    pnl = gross if is_open else t['profit_loss']
    out = {'pnl': pnl, 'pnl_pct': move * 100,
           'r_now': (pnl / t['risk_amount']) if t.get('risk_amount') else (move / risk_frac if risk_frac else None)}
    if is_open:
        out['to_stop_pct'] = abs(price - t['stop']) / price * 100 if t['stop'] else None
        out['to_target_pct'] = abs(t['target'] - price) / price * 100 if t['target'] else None
    return out


def line_or(frame, column, label, color, **style):
    """Line series from a frame column (empty when missing).

    Args:
        frame: DataFrame.
        column: Column name.
        label: Legend text.
        color: CSS colour.
        **style: Extra series options.

    Returns:
        Series dict.
    """
    series = pd.to_numeric(frame[column], errors='coerce') if column in frame else pd.Series(dtype=float)
    return line(column, label, color, series, **style)
