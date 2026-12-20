"""
Scanner Celery tasks module.
Imports all tasks to make them discoverable by Celery.
"""
from .celery_tasks import (
    scan_binance_market,
    scan_futures_market,
    full_data_refresh,
    send_signal_notifications,
    cleanup_expired_signals,
    system_health_check,
    test_celery_task,
    check_and_close_paper_trades,
)

from .backtest_tasks import (
    run_backtest_async,
    run_optimization_async,
    generate_recommendations_async,
)

from .walkforward_tasks import (
    run_walkforward_optimization_async,
)

from .montecarlo_tasks import (
    run_montecarlo_simulation_async,
)

from .mltuning_tasks import (
    run_ml_tuning_async,
)

from .multi_timeframe_scanner import (
    scan_multi_timeframe,
    scan_1d_timeframe,
    scan_4h_timeframe,
    scan_1h_timeframe,
    scan_15m_timeframe,
)

from .futures_multi_timeframe_scanner import (
    scan_futures_1d,
    scan_futures_4h,
    scan_futures_1h,
    scan_futures_15m,
    scan_futures_5m,
)

from .golden_window_trader import (
    golden_window_auto_trader,
    check_gw_trades_status,
    sync_futures_trades_with_binance,
)

from .daytrade_scanner import (
    scan_daytrade,
)

from .daytrade_executor import (
    open_daytrade_positions,
    monitor_daytrade_positions,
)

from .daytrade_live_recovery import (
    reconcile_pending_live_daytrades_task,
)

from .swing_scanner import (
    scan_swing,
    monitor_swing_positions,
)

from .order_block_scanner import (
    scan_order_block,
    monitor_order_block_positions,
)

from .stock_meanrev_scanner import scan_stock_meanrev

from .stock_fvg_scanner import (
    scan_stock_fvg,
    monitor_stock_fvg,
)

from .breakout_retest_scanner import (
    scan_breakout_retest,
    monitor_breakout_retest,
)

__all__ = [
    'scan_daytrade',
    'open_daytrade_positions',
    'monitor_daytrade_positions',
    'reconcile_pending_live_daytrades_task',
    'scan_swing',
    'monitor_swing_positions',
    'scan_order_block',
    'monitor_order_block_positions',
    'scan_stock_meanrev',
    'scan_breakout_retest',
    'monitor_breakout_retest',
    'scan_stock_fvg',
    'monitor_stock_fvg',
    'scan_binance_market',
    'scan_futures_market',
    'full_data_refresh',
    'send_signal_notifications',
    'cleanup_expired_signals',
    'system_health_check',
    'test_celery_task',
    'check_and_close_paper_trades',
    'run_backtest_async',
    'run_optimization_async',
    'generate_recommendations_async',
    'run_walkforward_optimization_async',
    'run_montecarlo_simulation_async',
    'run_ml_tuning_async',
    'scan_multi_timeframe',
    'scan_1d_timeframe',
    'scan_4h_timeframe',
    'scan_1h_timeframe',
    'scan_15m_timeframe',
    'scan_futures_1d',
    'scan_futures_4h',
    'scan_futures_1h',
    'scan_futures_15m',
    'scan_futures_5m',
    'golden_window_auto_trader',
    'check_gw_trades_status',
    'sync_futures_trades_with_binance',
]
