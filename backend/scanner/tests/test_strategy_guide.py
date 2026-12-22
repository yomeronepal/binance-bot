"""Tests for the bot strategy guide endpoint."""
import pytest
from rest_framework.test import APIClient

from signals.strategy_guide import GUIDES
from signals.strategy_guide import common as c

pytestmark = pytest.mark.django_db


def test_formatters():
    """Values are shown the way traders read them."""
    assert c.pct(2.5) == '2.5%'
    assert c.rate(0.0004) == '0.04%'
    assert c.usd(10000) == '$10,000'
    assert c.usd(12.5) == '$12.50'
    assert c.times(10) == '10x'
    assert c.r_multiple(2.0) == '2R'
    assert c.on_off(False) == 'Off'
    assert c.joined([]) == 'Default list'


@pytest.mark.parametrize('bot', sorted(GUIDES))
def test_every_guide_renders(bot):
    """Each guide has sections and one value per column in every row."""
    res = APIClient().get(f'/api/strategy-guide/{bot}/')
    assert res.status_code == 200
    data = res.json()
    assert data['bot'] == bot
    assert data['sections'] and all(s['items'] for s in data['sections'])
    width = len(data['config']['columns'])
    rows = [r for g in data['config']['groups'] for r in g['rows']]
    assert rows and all(len(r['values']) == width for r in rows)


def test_stock_fvg_has_both_variants():
    """Bot A and Bot B sit side by side with their own values."""
    data = APIClient().get('/api/strategy-guide/stock-fvg/').json()
    assert data['config']['columns'] == ['Bot A', 'Bot B']
    rows = {r['key']: r['values'] for g in data['config']['groups'] for r in g['rows']}
    assert rows['rr'] == ['2R', '3R']
    assert rows['entry_level'] == ['BOTTOM', 'MID']
    assert rows['tickers'] == ['All stock perps', 'All stock perps']
    plans = data['sections'][1]['items']
    assert plans[0].startswith('Bot A: buy limit at the gap bottom')


def test_breakout_guide_uses_config():
    """Changing the config changes the written rules."""
    from signals.models.breakout_retest import BreakoutRetestConfig
    config = BreakoutRetestConfig.get_active()
    config.max_hold_hours = 48
    config.save()
    data = APIClient().get('/api/strategy-guide/breakout/').json()
    exits = next(s for s in data['sections'] if s['title'] == 'Exit')['items']
    assert any('Time exit after 48h' in item for item in exits)


def test_unknown_bot_is_404():
    """Unknown slugs return 404."""
    assert APIClient().get('/api/strategy-guide/nope/').status_code == 404
