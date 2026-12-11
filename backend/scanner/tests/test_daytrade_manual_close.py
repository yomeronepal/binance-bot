"""Unit tests for the day-trade manual-close exit price."""
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from signals.views import daytrade

TRADE = SimpleNamespace(symbol="SOLUSDT", entry_price=Decimal("60.15"))


def test_requested_price_is_used():
    """An exit price sent by the client wins over the market."""
    assert daytrade._manual_exit_price(TRADE, "57.03") == Decimal("57.03")


def test_market_price_when_none_sent():
    """Without a requested price the live market price is used."""
    with mock.patch.object(daytrade, "_live_prices", return_value={"SOLUSDT": Decimal("56.09")}):
        assert daytrade._manual_exit_price(TRADE, None) == Decimal("56.09")


def test_never_falls_back_to_entry_price():
    """No price and no market data gives None, not the entry price."""
    with mock.patch.object(daytrade, "_live_prices", return_value={}):
        assert daytrade._manual_exit_price(TRADE, "") is None
