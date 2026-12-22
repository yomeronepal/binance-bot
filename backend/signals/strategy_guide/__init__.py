"""Bot strategy guides: rules and live config for the frontend."""
from . import breakout, daytrade, stock_fvg, stock_meanrev

GUIDES = {
    'daytrade': daytrade.guide,
    'breakout': breakout.guide,
    'stock-meanrev': stock_meanrev.guide,
    'stock-fvg': stock_fvg.guide,
}


def build_guide(bot):
    """Strategy guide for one bot.

    Args:
        bot: Bot slug, a key of ``GUIDES``.

    Returns:
        Guide dict, or None for an unknown bot.
    """
    builder = GUIDES.get(bot)
    return builder() if builder else None
