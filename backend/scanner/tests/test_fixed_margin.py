"""Tests for fixed-margin sizing shared by the paper bots."""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from scanner.tasks import breakout_retest_scanner, stock_fvg_scanner
from signals.services.fixed_margin import (
    fixed_margin_size,
    planned_risk,
    sizing_label,
)

CONFIG = SimpleNamespace(margin_per_trade=Decimal('100'), leverage=10)


def test_size_matches_day_trading():
    """100 margin x 10x = 1,000 notional; risk is the loss at the stop."""
    sized = fixed_margin_size(CONFIG, Decimal('50'), Decimal('48.5'))
    assert sized['notional'] == Decimal('1000.00')
    assert sized['margin'] == Decimal('100.00')
    assert sized['quantity'] == Decimal('20')
    assert sized['risk'] == Decimal('30.00')


def test_size_without_stop_has_zero_risk():
    """Bots without a stop still get the same notional."""
    sized = fixed_margin_size(CONFIG, Decimal('200'))
    assert sized['quantity'] == Decimal('5') and sized['risk'] == Decimal('0.00')


@pytest.mark.parametrize('entry,stop', [(Decimal('0'), Decimal('1')), (Decimal('10'), Decimal('10'))])
def test_size_rejects_bad_inputs(entry, stop):
    """A zero entry or a zero stop distance cannot be sized."""
    assert fixed_margin_size(CONFIG, entry, stop) is None


def test_label_and_planned_risk():
    """Guides show the same wording as Day Trading."""
    assert sizing_label(CONFIG) == '$100 margin × 10x = $1,000 position'
    assert planned_risk(CONFIG, 100.0, 97.0) == pytest.approx(30.0)
    assert planned_risk(CONFIG, 0, 97.0) is None


def test_breakout_sizes_with_fixed_margin():
    """Breakout no longer depends on equity or a risk percent."""
    sized = breakout_retest_scanner.size_position(CONFIG, Decimal('100'), Decimal('103'))
    assert sized['notional'] == Decimal('1000.00') and sized['risk'] == Decimal('30.00')


def test_stock_fvg_rejects_stop_above_entry():
    """Stock FVG is long only, so a stop above the entry is refused."""
    assert stock_fvg_scanner.size_position(CONFIG, Decimal('100'), Decimal('101')) is None
    sized = stock_fvg_scanner.size_position(CONFIG, Decimal('100'), Decimal('97.5'))
    assert sized['margin'] == Decimal('100.00') and sized['risk'] == Decimal('25.00')
