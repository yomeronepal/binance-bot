"""Tests that live day-trade orders can never end up untracked."""
import asyncio
import time
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from scanner.tasks import daytrade_live as live
from scanner.tasks import daytrade_live_recovery as recovery
from signals.services.futures_trader import OrphanedPositionError

RESULT = {"quantity": Decimal("0.5"), "entry_price": Decimal("100"), "order_id": 42,
          "sl_order_id": "7", "tp_order_id": "8", "warnings": []}


def make_trade(**fields):
    """A PENDING FuturesTrade stand-in."""
    values = {"id": 1, "symbol": "SOLUSDT", "direction": "SHORT", "status": "PENDING",
              "quantity": Decimal("0"), "entry_price": None, "error_message": live.PENDING_NOTE}
    values.update(fields)
    return mock.MagicMock(**values)


def make_signal():
    """A DayTradeSignal stand-in."""
    return mock.MagicMock(symbol="SOLUSDT", direction="SHORT", meta={}, stop_loss=102, tp1=94)


def test_success_opens_claimed_row():
    """A filled order turns the claim OPEN with its order ids."""
    trade, signal = make_trade(), make_signal()
    live._record_outcome(trade, signal, RESULT, None)
    assert trade.status == "OPEN" and trade.quantity == Decimal("0.5")
    assert (trade.sl_order_id, trade.tp_order_id) == ("7", "8")
    assert signal.meta["live_order_id"] == "42"


def test_missing_sl_is_flagged():
    """An OPEN row without an SL order says so."""
    trade = make_trade()
    live._record_outcome(trade, make_signal(), {**RESULT, "sl_order_id": None}, None)
    assert "no SL order" in trade.error_message


def test_failed_entry_cancels_claim():
    """An attempt that never filled leaves a CANCELLED row."""
    trade = make_trade()
    live._record_outcome(trade, make_signal(), None, RuntimeError("Entry not filled"))
    assert trade.status == "CANCELLED"
    assert "Entry not filled" in trade.error_message


def test_orphan_is_recorded_and_alerted():
    """A filled entry without SL is stored as ORPHANED and pushed."""
    trade = make_trade()
    orphan = OrphanedPositionError("SOLUSDT", "SHORT", Decimal("0.5"), Decimal("100"), "SL failed")
    with mock.patch.object(live, "alert_operator") as alert:
        live._record_outcome(trade, make_signal(), None, orphan)
    assert trade.status == "FAILED" and "ORPHANED" in trade.error_message
    assert trade.quantity == Decimal("0.5")
    alert.assert_called_once()


def test_late_fill_is_still_recorded():
    """If the caller stops waiting, the worker still books the fill."""
    async def slow_submit(*args):
        await asyncio.sleep(0.3)
        return RESULT

    trade, signal = make_trade(), make_signal()
    with mock.patch.object(live, "_submit_orders", slow_submit), \
            mock.patch.object(live, "close_old_connections"), \
            mock.patch.object(live, "ORDER_WAIT_SECONDS", 0.05):
        finished = live._execute_in_worker(trade, signal, ())
        assert not finished and trade.status == "PENDING"
        time.sleep(0.6)
    assert trade.status == "OPEN"


def test_claim_happens_before_any_order():
    """The claim comes first; an in-flight order still counts as opened."""
    calls = []
    settings = SimpleNamespace(leverage=10, per_trade_amount=Decimal("10"))
    trade = make_trade()
    with mock.patch.object(live, "_live_gates_open", return_value=(settings, "ok")), \
            mock.patch.object(live, "_claim_live_trade",
                              side_effect=lambda *a: calls.append("claim") or trade), \
            mock.patch.object(live, "_execute_in_worker",
                              side_effect=lambda *a: calls.append("order") or False):
        assert live.maybe_execute_live_daytrade(make_signal()) is trade
    assert calls == ["claim", "order"]


def test_claimed_signal_is_not_retried():
    """A signal with a claimed trade is treated as already executed."""
    signal = make_signal()
    signal.meta = {"live_futures_trade_id": 5}
    assert live._already_attempted(signal)
    assert not live._already_attempted(make_signal())


def test_matching_position_checks_side():
    """Only a position on the same symbol and side matches."""
    trade = make_trade()
    short = {"symbol": "SOLUSDT", "positionAmt": "-0.5", "entryPrice": "100"}
    long = {"symbol": "SOLUSDT", "positionAmt": "0.5", "entryPrice": "100"}
    assert recovery.matching_position([long, short], trade) is short
    assert recovery.matching_position([long], trade) is None


def test_stale_claim_without_position_is_cancelled():
    """Nothing on Binance means the attempt left no position."""
    trade = make_trade()
    assert recovery.resolve_claim(trade, [], {}) == "cancelled"
    assert trade.status == "CANCELLED"


def test_stale_claim_with_position_is_adopted():
    """A position found on Binance is adopted as OPEN and alerted."""
    trade = make_trade()
    pos = {"symbol": "SOLUSDT", "positionAmt": "-0.5", "entryPrice": "100.5"}
    with mock.patch.object(recovery, "_tracked_elsewhere", return_value=False), \
            mock.patch.object(recovery, "alert_operator") as alert:
        assert recovery.resolve_claim(trade, [pos], {"SOLUSDT": False}) == "adopted"
    assert trade.status == "OPEN" and trade.quantity == Decimal("0.5")
    assert trade.entry_price == Decimal("100.5")
    assert "no SL order" in trade.error_message
    alert.assert_called_once()


def test_position_held_by_another_trade_is_flagged():
    """A shared symbol/side is not silently adopted."""
    trade = make_trade()
    pos = {"symbol": "SOLUSDT", "positionAmt": "-1", "entryPrice": "100"}
    with mock.patch.object(recovery, "_tracked_elsewhere", return_value=True), \
            mock.patch.object(recovery, "alert_operator") as alert:
        assert recovery.resolve_claim(trade, [pos], {}) == "ambiguous"
    assert trade.status == "FAILED"
    alert.assert_called_once()


def test_binance_outage_leaves_claims_pending():
    """When Binance cannot be read, claims are retried later."""
    trade = make_trade()

    async def down(symbols):
        raise RuntimeError("timeout")

    with mock.patch.object(recovery, "stale_pending_trades", return_value=[trade]), \
            mock.patch.object(recovery, "_fetch_exchange_state", down):
        assert recovery.reconcile_pending_live_daytrades()["error"] == "timeout"
    assert trade.status == "PENDING"
