"""Lookup of journal adapters by bot name."""
from . import breakout, daytrade, stockfvg

ADAPTERS = {daytrade.BOT: daytrade, breakout.BOT: breakout, stockfvg.BOT: stockfvg}
KINDS = ('signal', 'trade')


def adapter_for(bot, kind):
    """Adapter module for a bot, validating the kind.

    Args:
        bot: Bot key.
        kind: 'signal' or 'trade'.

    Returns:
        Adapter module, or None when either is unknown.
    """
    if kind not in KINDS:
        return None
    return ADAPTERS.get(bot)
