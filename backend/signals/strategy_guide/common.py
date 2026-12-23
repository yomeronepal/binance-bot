"""Shared helpers for the bot strategy guides.

A guide is a plain dict the frontend renders as is: a header, the
rules written out with the live config values, and the config rows
grouped by topic with one value column per config object.
"""
from decimal import Decimal

FORMATTERS = {}


def formatter(kind):
    """Register a value formatter under a kind name.

    Args:
        kind: Name used in config row specs.

    Returns:
        Decorator that stores the function.
    """
    def register(fn):
        FORMATTERS[kind] = fn
        return fn
    return register


def num(value):
    """Short number text without trailing zeros.

    Args:
        value: int, float or Decimal.

    Returns:
        Text such as '2.5' or '10'.
    """
    return f'{float(value):g}'


@formatter('pct')
def pct(value):
    """Percent text, e.g. '2.5%'."""
    return f'{num(value)}%'


@formatter('rate')
def rate(value):
    """Fraction as percent text, e.g. 0.0004 -> '0.04%'."""
    return f'{float(value) * 100:g}%'


@formatter('usd')
def usd(value):
    """Dollar text, e.g. '$10,000'."""
    return f'${float(value):,.2f}'.replace('.00', '')


@formatter('x')
def times(value):
    """Multiplier text, e.g. '10x'."""
    return f'{num(value)}x'


@formatter('r')
def r_multiple(value):
    """R multiple text, e.g. '2R'."""
    return f'{num(value)}R'


@formatter('bool')
def on_off(value):
    """'On' or 'Off'."""
    return 'On' if value else 'Off'


@formatter('list')
def joined(value):
    """Comma separated list, or 'Default list' when empty."""
    return ', '.join(value) if value else 'Default list'


@formatter('plain')
def plain(value):
    """Value as short text."""
    if isinstance(value, (float, Decimal)):
        return num(value)
    return str(value)


def help_for(obj, key):
    """Model help text of a field, empty when it has none.

    Args:
        obj: Model instance.
        key: Field name.

    Returns:
        Help text string.
    """
    try:
        return str(obj._meta.get_field(key).help_text or '')
    except Exception:
        return ''


def row(objects, key, label, kind='plain', unit=''):
    """One config row with a value per config object.

    Args:
        objects: Config objects shown as columns.
        key: Attribute name.
        label: Row label.
        kind: Formatter name.
        unit: Text added after each value.

    Returns:
        Row dict.
    """
    fmt = FORMATTERS[kind]
    values = [f'{fmt(getattr(obj, key))}{unit}' for obj in objects]
    return {'key': key, 'label': label, 'help': help_for(objects[0], key), 'values': values}


def group(title, objects, specs):
    """Config group built from row specs.

    Args:
        title: Group title.
        objects: Config objects shown as columns.
        specs: Tuples of (key, label[, kind[, unit]]).

    Returns:
        Group dict.
    """
    return {'title': title, 'rows': [row(objects, *spec) for spec in specs]}


def section(title, icon, items):
    """Guide section with its bullet points.

    Args:
        title: Section title.
        icon: Icon name the frontend maps to a lucide icon.
        items: Bullet strings; empty ones are dropped.

    Returns:
        Section dict.
    """
    return {'title': title, 'icon': icon, 'items': [item for item in items if item]}


def funding_item(enforced):
    """Funding crowding rule bullet, enforced or tag-only.

    Args:
        enforced: Whether the bot's funding filter switch is on.

    Returns:
        String.
    """
    rule = 'shorts when 3-day funding is below 0, longs when it is above 0.01% per 8h'
    if enforced:
        return f'Funding filter on: skips {rule}'
    return f'Funding filter tag only: records whether it would skip {rule}'
