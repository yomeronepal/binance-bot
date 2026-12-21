"""
Celery configuration for Binance Trading Bot project.
Handles periodic tasks, background jobs, and monitoring.
"""
import os
from celery import Celery
from celery.schedules import crontab

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

app = Celery('binance_bot')

app.config_from_object('django.conf:settings', namespace='CELERY')

app.autodiscover_tasks()

app.conf.beat_schedule = {

    'scan-1d-timeframe': {
        'task': 'scanner.tasks.multi_timeframe_scanner.scan_1d_timeframe',
        'schedule': crontab(minute=5, hour=0),
        'options': {'expires': 3600.0},
    },

    'scan-4h-timeframe': {
        'task': 'scanner.tasks.multi_timeframe_scanner.scan_4h_timeframe',
        'schedule': crontab(minute=5, hour='0,4,8,12,16,20'),
        'options': {'expires': 1800.0},
    },

    'scan-1h-timeframe': {
        'task': 'scanner.tasks.multi_timeframe_scanner.scan_1h_timeframe',
        'schedule': crontab(minute=5),
        'options': {'expires': 1800.0},
    },

    'scan-30m-timeframe': {
        'task': 'scanner.tasks.multi_timeframe_scanner.scan_30m_timeframe',
        'schedule': crontab(minute='*/30'),
        'options': {'expires': 1800.0},
    },

    'scan-15m-timeframe': {
        'task': 'scanner.tasks.multi_timeframe_scanner.scan_15m_timeframe',
        'schedule': crontab(minute='*/15'),
        'options': {'expires': 900.0},
    },


    'scan-futures-1d-timeframe': {
        'task': 'scanner.tasks.futures_multi_timeframe_scanner.scan_futures_1d',
        'schedule': crontab(minute=15, hour=0),
        'options': {'expires': 3600.0},
    },

    'scan-futures-4h-timeframe': {
        'task': 'scanner.tasks.futures_multi_timeframe_scanner.scan_futures_4h',
        'schedule': crontab(minute=15, hour='0,4,8,12,16,20'),
        'options': {'expires': 1800.0},
    },

    'scan-futures-1h-timeframe': {
        'task': 'scanner.tasks.futures_multi_timeframe_scanner.scan_futures_1h',
        'schedule': crontab(minute=15),
        'options': {'expires': 1800.0},
    },

    'scan-futures-30m-timeframe': {
        'task': 'scanner.tasks.futures_multi_timeframe_scanner.scan_futures_30m',
        'schedule': crontab(minute='7,37'),
        'options': {'expires': 1800.0},
    },

    'scan-futures-15m-timeframe': {
        'task': 'scanner.tasks.futures_multi_timeframe_scanner.scan_futures_15m',
        'schedule': crontab(minute='7,22,37,52'),
        'options': {'expires': 900.0},
    },


    'full-data-refresh': {
        'task': 'scanner.tasks.celery_tasks.full_data_refresh',
        'schedule': crontab(minute=0, hour='*/4'),
        'options': {'expires': 3600.0},
    },

    'cleanup-expired-signals': {
        'task': 'scanner.tasks.celery_tasks.cleanup_expired_signals',
        'schedule': 300.0,
    },

    'system-health-check': {
        'task': 'scanner.tasks.celery_tasks.system_health_check',
        'schedule': crontab(minute='*/15'),
        'options': {'expires': 1200.0},
    },

    'check-paper-trades': {
        'task': 'scanner.tasks.celery_tasks.check_and_close_paper_trades',
        'schedule': 30.0,
        'options': {'expires': 25.0},
    },

    'golden-window-auto-trader': {
        'task': 'scanner.tasks.golden_window_trader.golden_window_auto_trader',
        'schedule': 30.0,
        'options': {'expires': 25.0},
    },

    'sync-futures-trades': {
        'task': 'scanner.tasks.golden_window_trader.sync_futures_trades_with_binance',
        'schedule': 30.0,
        'options': {'expires': 25.0},
    },

    'monitor-fibonacci-pullbacks': {
        'task': 'scanner.tasks.celery_tasks.monitor_fibonacci_pullbacks',
        'schedule': 30.0,
        'options': {'expires': 25.0},
    },

    'check-stale-cache': {
        'task': 'signals.check_stale_cache',
        'schedule': crontab(minute='10,40'),
    },

    'monitor-config-performance': {
        'task': 'signals.monitor_config_performance',
        'schedule': crontab(minute=0, hour='*/6'),
    },

    'monthly-balance-rebalance': {
        'task': 'signals.monthly_balance_rebalance',
        'schedule': crontab(minute=0, hour=0, day_of_month=1),
        'options': {'expires': 1800.0},
    },

    'optimize-trading-sessions-monthly': {
        'task': 'signals.optimize_golden_windows',
        'schedule': crontab(minute=30, hour=0, day_of_month=1),
        'options': {'expires': 3600.0},
    },

    'optimize-daytrade-sessions-daily': {
        'task': 'signals.optimize_daytrade_sessions',
        'schedule': crontab(minute=45, hour=0),
        'options': {'expires': 3600.0},
    },

    'snapshot-monthly-top-performers': {
        'task': 'signals.compute_monthly_top_performers',
        'schedule': crontab(minute=30, hour=3, day_of_month=1),
        'options': {'expires': 3600.0},
    },

    'check-trading-session-activation': {
        'task': 'scanner.tasks.celery_tasks.check_trading_session_activation',
        'schedule': 60.0,
        'options': {'expires': 55.0},
    },


    'scan-daytrade': {
        'task': 'scanner.tasks.daytrade_scanner.scan_daytrade',
        'schedule': crontab(minute='1,16,31,46'),
        'options': {'expires': 55.0},
    },

    'open-daytrade-positions': {
        'task': 'scanner.tasks.daytrade_executor.open_daytrade_positions',
        'schedule': crontab(minute='*/1'),
        'options': {'expires': 55.0},
    },

    'monitor-daytrade-positions': {
        'task': 'scanner.tasks.daytrade_executor.monitor_daytrade_positions',
        'schedule': crontab(minute='*/1'),
        'options': {'expires': 55.0},
    },

    'reconcile-pending-live-daytrades': {
        'task': 'scanner.tasks.daytrade_live_recovery.reconcile_pending_live_daytrades',
        'schedule': crontab(minute='*/2'),
        'options': {'expires': 110.0},
    },


    'scan-swing': {
        'task': 'scanner.tasks.swing_scanner.scan_swing',
        'schedule': crontab(minute=2, hour='0,4,8,12,16,20'),
        'options': {'expires': 300.0},
    },

    'monitor-swing-positions': {
        'task': 'scanner.tasks.swing_scanner.monitor_swing_positions',
        'schedule': crontab(minute='*/5'),
        'options': {'expires': 280.0},
    },

    'scan-order-block': {
        'task': 'scanner.tasks.order_block_scanner.scan_order_block',
        'schedule': crontab(minute=2, hour='0,4,8,12,16,20'),
        'options': {'expires': 300.0},
    },

    'monitor-order-block-positions': {
        'task': 'scanner.tasks.order_block_scanner.monitor_order_block_positions',
        'schedule': crontab(minute='*/5'),
        'options': {'expires': 280.0},
    },

    'scan-stock-meanrev': {
        'task': 'scanner.tasks.stock_meanrev_scanner.scan_stock_meanrev',
        'schedule': crontab(minute=20),
        'options': {'expires': 3000.0},
    },

    'scan-breakout-retest': {
        'task': 'scanner.tasks.breakout_retest_scanner.scan_breakout_retest',
        'schedule': crontab(minute='1,16,31,46'),
        'options': {'expires': 600.0},
    },

    'monitor-breakout-retest': {
        'task': 'scanner.tasks.breakout_retest_scanner.monitor_breakout_retest',
        'schedule': crontab(minute='*'),
        'options': {'expires': 55.0},
    },

    'scan-stock-fvg': {
        'task': 'scanner.tasks.stock_fvg_scanner.scan_stock_fvg',
        'schedule': crontab(minute=25),
        'options': {'expires': 3000.0},
    },

    'monitor-stock-fvg': {
        'task': 'scanner.tasks.stock_fvg_scanner.monitor_stock_fvg',
        'schedule': crontab(minute='*/5'),
        'options': {'expires': 280.0},
    },

}

app.conf.update(
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    timezone='UTC',
    enable_utc=True,

    task_track_started=True,
    task_time_limit=30 * 60,
    task_soft_time_limit=25 * 60,

    result_expires=3600,
    result_extended=True,

    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=1000,

    task_routes={
        'scanner.tasks.celery_tasks.scan_binance_market': {'queue': 'scanner'},
        'scanner.tasks.celery_tasks.scan_futures_market': {'queue': 'scanner'},
        'scanner.tasks.celery_tasks.full_data_refresh': {'queue': 'scanner'},
        'scanner.tasks.celery_tasks.send_signal_notifications': {'queue': 'notifications'},
        'scanner.tasks.celery_tasks.cleanup_expired_signals': {'queue': 'celery'},
        'scanner.tasks.celery_tasks.system_health_check': {'queue': 'celery'},
        'scanner.tasks.celery_tasks.check_and_close_paper_trades': {'queue': 'paper_trading'},
        'scanner.tasks.golden_window_trader.golden_window_auto_trader': {'queue': 'futures_trading'},
        'scanner.tasks.golden_window_trader.sync_futures_trades_with_binance': {'queue': 'futures_trading'},
        'scanner.tasks.backtest_tasks.run_backtest_async': {'queue': 'backtesting'},
        'scanner.tasks.backtest_tasks.run_optimization_async': {'queue': 'backtesting'},
        'scanner.tasks.backtest_tasks.generate_recommendations_async': {'queue': 'backtesting'},
        'scanner.tasks.walkforward_tasks.run_walkforward_optimization_async': {'queue': 'backtesting'},
        'scanner.tasks.montecarlo_tasks.run_montecarlo_simulation_async': {'queue': 'backtesting'},
        'scanner.tasks.mltuning_tasks.run_ml_tuning_async': {'queue': 'backtesting'},
        'scanner.tasks.multi_timeframe_scanner.scan_1d_timeframe': {'queue': 'scanner'},
        'scanner.tasks.multi_timeframe_scanner.scan_4h_timeframe': {'queue': 'scanner'},
        'scanner.tasks.multi_timeframe_scanner.scan_1h_timeframe': {'queue': 'scanner'},
        'scanner.tasks.multi_timeframe_scanner.scan_30m_timeframe': {'queue': 'scanner'},
        'scanner.tasks.multi_timeframe_scanner.scan_15m_timeframe': {'queue': 'scanner'},
        'scanner.tasks.multi_timeframe_scanner.scan_multi_timeframe': {'queue': 'scanner'},
        'scanner.tasks.futures_multi_timeframe_scanner.scan_futures_1d': {'queue': 'scanner'},
        'scanner.tasks.futures_multi_timeframe_scanner.scan_futures_4h': {'queue': 'scanner'},
        'scanner.tasks.futures_multi_timeframe_scanner.scan_futures_1h': {'queue': 'scanner'},
        'scanner.tasks.futures_multi_timeframe_scanner.scan_futures_30m': {'queue': 'scanner'},
        'scanner.tasks.futures_multi_timeframe_scanner.scan_futures_15m': {'queue': 'scanner'},
        'scanner.tasks.futures_multi_timeframe_scanner.scan_futures_5m': {'queue': 'scanner'},
        'scanner.tasks.daytrade_scanner.scan_daytrade': {'queue': 'daytrade'},
        'scanner.tasks.daytrade_executor.open_daytrade_positions': {'queue': 'daytrade'},
        'scanner.tasks.daytrade_executor.monitor_daytrade_positions': {'queue': 'daytrade'},
        'scanner.tasks.daytrade_live_recovery.reconcile_pending_live_daytrades': {'queue': 'daytrade'},
        'scanner.tasks.swing_scanner.scan_swing': {'queue': 'daytrade'},
        'scanner.tasks.swing_scanner.monitor_swing_positions': {'queue': 'daytrade'},
        'scanner.tasks.order_block_scanner.scan_order_block': {'queue': 'daytrade'},
        'scanner.tasks.order_block_scanner.monitor_order_block_positions': {'queue': 'daytrade'},
        'scanner.tasks.stock_meanrev_scanner.scan_stock_meanrev': {'queue': 'daytrade'},
        'scanner.tasks.breakout_retest_scanner.scan_breakout_retest': {'queue': 'daytrade'},
        'scanner.tasks.breakout_retest_scanner.monitor_breakout_retest': {'queue': 'daytrade'},
        'scanner.tasks.stock_fvg_scanner.scan_stock_fvg': {'queue': 'daytrade'},
        'scanner.tasks.stock_fvg_scanner.monitor_stock_fvg': {'queue': 'daytrade'},
    },
)


@app.task(bind=True, ignore_result=True)
def debug_task(self):
    """Debug task for testing Celery setup."""
    print(f'Request: {self.request!r}')
    return 'Celery is working!'
