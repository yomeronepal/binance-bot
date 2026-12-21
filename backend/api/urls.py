"""
API URL Configuration
"""
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views
from signals.views import (
    SymbolViewSet,
    SignalViewSet,
    UserSubscriptionViewSet,
    AnalyticsViewSet,
    TradingSessionViewSet
)
from signals.views.paper_trading import PaperTradeViewSet, PaperAccountViewSet
from signals.views.public_dashboard import public_paper_trading_dashboard
from signals.views.public_dashboard_optimized import (
    optimized_dashboard,
    dashboard_lightweight,
    clear_dashboard_cache
)
from signals.views.public_paper_trading import (
    public_paper_trades_list,
    public_performance,
    public_open_positions,
    public_summary,
    public_close_trade,
    public_report,
    trade_replay,
    signal_chart,
    public_export,
    public_macro_status,
    public_equity_macro_status,
    public_commodity_macro_status,
)
from signals.views.backtest import (
    BacktestViewSet,
    OptimizationViewSet,
    RecommendationViewSet
)
from signals.views.walkforward import WalkForwardOptimizationViewSet
from signals.views.montecarlo import MonteCarloSimulationViewSet
from signals.views.mltuning import MLTuningJobViewSet, MLModelViewSet
from signals.views.strategy_performance import strategy_performance
from signals.views.strategy_performance_optimized import (
    strategy_performance_optimized,
    strategy_performance_lite,
    clear_performance_cache
)
from signals.views.optimization import (
    optimization_history,
    config_history,
    active_configs,
    trade_counter_status,
    trigger_manual_optimization,
    optimization_run_detail,
    config_comparison,
    learning_metrics,
    apply_config
)
from signals.views.futures import (
    futures_settings,
    toggle_futures_trading,
    futures_trades_list,
    futures_open_positions,
    close_futures_trade,
    futures_summary,
    futures_trade_detail,
    fear_greed_status,
    futures_report,
    futures_balance,
    futures_export,
)
from signals.views.market import get_order_book
from signals.views.chart import chart_annotations, delete_annotation, fibonacci_setup
from signals.views.blacklist import BlacklistedSymbolViewSet
from signals.views.push import subscribe_push, unsubscribe_push, push_status, subscribe_push_public
from signals.views.top_performers import top_performers, top_performers_periods
from signals.views.swing import (
    swing_trades_list,
    swing_open_positions,
    swing_summary,
    swing_close_trade,
    swing_signals_list,
)
from signals.views.order_block import (
    order_block_trades_list,
    order_block_open_positions,
    order_block_summary,
    order_block_close_trade,
    order_block_signals_list,
)
from signals.views.breakout_retest import (
    breakout_retest_trades_list,
    breakout_retest_open_positions,
    breakout_retest_summary,
    breakout_retest_close_trade,
    breakout_retest_signals_list,
)
from signals.views.stock_meanrev import (
    stock_meanrev_trades_list,
    stock_meanrev_open_positions,
    stock_meanrev_summary,
    stock_meanrev_close_trade,
    stock_meanrev_signals_list,
)
from signals.views.journal import journal_chart, journal_document, journal_note
from signals.views.stock_fvg import (
    stock_fvg_orders_list,
    stock_fvg_scan_now,
    stock_fvg_scan_status,
    stock_fvg_signals,
    stock_fvg_trades_list,
    stock_fvg_open_positions,
    stock_fvg_summary,
    stock_fvg_close_trade,
)
from signals.views.daytrade import (
    daytrade_signals_list,
    daytrade_trades_list,
    daytrade_open_positions,
    daytrade_summary,
    daytrade_close_trade,
    daytrade_sessions_list,
    daytrade_report,
)

app_name = 'api'

# DRF Router for ViewSets
router = DefaultRouter()
router.register(r'symbols', SymbolViewSet, basename='symbol')
router.register(r'signals', SignalViewSet, basename='signal')
router.register(r'subscriptions', UserSubscriptionViewSet, basename='subscription')
router.register(r'analytics', AnalyticsViewSet, basename='analytics')
router.register(r'paper-trades', PaperTradeViewSet, basename='paper-trade')  # User-specific (auth required)
router.register(r'dev/paper', PaperAccountViewSet, basename='paper-account')

# Backtesting endpoints
router.register(r'backtest', BacktestViewSet, basename='backtest')
router.register(r'optimization', OptimizationViewSet, basename='optimization')
router.register(r'recommendations', RecommendationViewSet, basename='recommendations')

# Walk-Forward Optimization endpoints
router.register(r'walkforward', WalkForwardOptimizationViewSet, basename='walkforward')

# Monte Carlo Simulation endpoints
router.register(r'montecarlo', MonteCarloSimulationViewSet, basename='montecarlo')

# ML-Based Tuning endpoints
router.register(r'mltuning', MLTuningJobViewSet, basename='mltuning')
router.register(r'mlmodels', MLModelViewSet, basename='mlmodel')

# Blacklist endpoints
router.register(r'blacklist', BlacklistedSymbolViewSet, basename='blacklist')

# Trading Sessions endpoints
router.register(r'trading-sessions', TradingSessionViewSet, basename='trading-session')

urlpatterns = [
    path('health/', views.health_check, name='health-check'),
    path('trading-session/', views.trading_session_status, name='trading-session'),

    # Public paper trading endpoints (no auth required)
    path('public/paper-trading/', public_paper_trades_list, name='public-paper-trades'),
    path('public/paper-trading/performance/', public_performance, name='public-performance'),
    path('public/paper-trading/open-positions/', public_open_positions, name='public-open-positions'),
    path('public/paper-trading/summary/', public_summary, name='public-summary'),
    path('public/paper-trading/<int:trade_id>/close/', public_close_trade, name='public-close-trade'),
    path('public/paper-trading/report/', public_report, name='public-report'),
    path('public/paper-trading/export/', public_export, name='public-paper-trading-export'),
    path('public/macro-status/', public_macro_status, name='public-macro-status'),
    path('public/equity-macro-status/', public_equity_macro_status, name='public-equity-macro-status'),
    path('public/commodity-macro-status/', public_commodity_macro_status, name='public-commodity-macro-status'),
    path('public/paper-trading/<int:trade_id>/replay/', trade_replay, name='trade-replay'),
    path('public/signal/<int:signal_id>/chart/', signal_chart, name='signal-chart'),
    path('public/paper-trading/dashboard/', optimized_dashboard, name='public-dashboard'),
    path('public/paper-trading/dashboard/legacy/', public_paper_trading_dashboard, name='public-dashboard-legacy'),

    # OPTIMIZED Dashboard endpoints (10x faster)
    path('public/dashboard/v2/', optimized_dashboard, name='optimized-dashboard'),  # Recommended
    path('public/dashboard/lite/', dashboard_lightweight, name='lite-dashboard'),   # Ultra-fast
    path('public/dashboard/clear-cache/', clear_dashboard_cache, name='clear-dashboard-cache'),

    # Strategy Performance endpoints
    path('strategy/performance/', strategy_performance, name='strategy-performance'),  # Original (requires auth)

    # OPTIMIZED Strategy Performance endpoints (10-50x faster, public access)
    path('strategy/performance/v2/', strategy_performance_optimized, name='strategy-performance-v2'),  # Recommended
    path('strategy/performance/lite/', strategy_performance_lite, name='strategy-performance-lite'),   # Ultra-fast
    path('strategy/performance/clear-cache/', clear_performance_cache, name='clear-performance-cache'),

    # Auto-Optimization & Learning endpoints
    path('learning/history/', optimization_history, name='optimization-history'),
    path('learning/configs/', config_history, name='config-history'),
    path('learning/configs/active/', active_configs, name='active-configs'),
    path('learning/counters/', trade_counter_status, name='trade-counters'),
    path('learning/optimize/', trigger_manual_optimization, name='trigger-optimization'),
    path('learning/runs/<str:run_id>/', optimization_run_detail, name='optimization-detail'),
    path('learning/compare/', config_comparison, name='config-comparison'),
    path('learning/metrics/', learning_metrics, name='learning-metrics'),
    path('learning/configs/<int:config_id>/apply/', apply_config, name='apply-config'),

    # Futures Trading endpoints
    path('futures/settings/', futures_settings, name='futures-settings'),
    path('futures/toggle/', toggle_futures_trading, name='futures-toggle'),
    path('futures/trades/', futures_trades_list, name='futures-trades'),
    path('futures/trades/<int:trade_id>/', futures_trade_detail, name='futures-trade-detail'),
    path('futures/trades/<int:trade_id>/close/', close_futures_trade, name='futures-close-trade'),
    path('futures/positions/', futures_open_positions, name='futures-positions'),
    path('futures/summary/', futures_summary, name='futures-summary'),
    path('futures/balance/', futures_balance, name='futures-balance'),
    path('futures/fear-greed/', fear_greed_status, name='fear-greed-status'),
    path('futures/report/', futures_report, name='futures-report'),
    path('futures/export/', futures_export, name='futures-export'),

    # Day-Trade (15m Market Structure) endpoints
    path('daytrade/signals/', daytrade_signals_list, name='daytrade-signals'),
    path('daytrade/trades/', daytrade_trades_list, name='daytrade-trades'),
    path('daytrade/positions/', daytrade_open_positions, name='daytrade-positions'),
    path('daytrade/summary/', daytrade_summary, name='daytrade-summary'),
    path('daytrade/sessions/', daytrade_sessions_list, name='daytrade-sessions'),
    path('daytrade/report/', daytrade_report, name='daytrade-report'),
    path('daytrade/trades/<int:trade_id>/close/', daytrade_close_trade, name='daytrade-close-trade'),

    path('swing/signals/', swing_signals_list, name='swing-signals'),
    path('swing/trades/', swing_trades_list, name='swing-trades'),
    path('swing/positions/', swing_open_positions, name='swing-positions'),
    path('swing/summary/', swing_summary, name='swing-summary'),
    path('swing/trades/<int:trade_id>/close/', swing_close_trade, name='swing-close-trade'),
    path('order-block/signals/', order_block_signals_list, name='order-block-signals'),
    path('order-block/trades/', order_block_trades_list, name='order-block-trades'),
    path('order-block/positions/', order_block_open_positions, name='order-block-positions'),
    path('order-block/summary/', order_block_summary, name='order-block-summary'),
    path('order-block/trades/<int:trade_id>/close/', order_block_close_trade, name='order-block-close-trade'),
    path('breakout-retest/signals/', breakout_retest_signals_list, name='breakout-retest-signals'),
    path('breakout-retest/trades/', breakout_retest_trades_list, name='breakout-retest-trades'),
    path('breakout-retest/positions/', breakout_retest_open_positions, name='breakout-retest-positions'),
    path('breakout-retest/summary/', breakout_retest_summary, name='breakout-retest-summary'),
    path('breakout-retest/trades/<int:trade_id>/close/', breakout_retest_close_trade,
         name='breakout-retest-close-trade'),
    path('stock-meanrev/signals/', stock_meanrev_signals_list, name='stock-meanrev-signals'),
    path('stock-meanrev/trades/', stock_meanrev_trades_list, name='stock-meanrev-trades'),
    path('stock-meanrev/positions/', stock_meanrev_open_positions, name='stock-meanrev-positions'),
    path('stock-meanrev/summary/', stock_meanrev_summary, name='stock-meanrev-summary'),
    path('stock-meanrev/trades/<int:trade_id>/close/', stock_meanrev_close_trade,
         name='stock-meanrev-close-trade'),
    path('stock-fvg/orders/', stock_fvg_orders_list, name='stock-fvg-orders'),
    path('journal/<str:bot>/<str:kind>/<int:pk>/', journal_document, name='journal-document'),
    path('journal/<str:bot>/<str:kind>/<int:pk>/chart/', journal_chart, name='journal-chart'),
    path('journal/<str:bot>/<str:kind>/<int:pk>/note/', journal_note, name='journal-note'),
    path('stock-fvg/signals/', stock_fvg_signals, name='stock-fvg-signals'),
    path('stock-fvg/scan/', stock_fvg_scan_status, name='stock-fvg-scan-status'),
    path('stock-fvg/scan/run/', stock_fvg_scan_now, name='stock-fvg-scan-now'),
    path('stock-fvg/<str:variant>/trades/', stock_fvg_trades_list, name='stock-fvg-trades'),
    path('stock-fvg/<str:variant>/positions/', stock_fvg_open_positions, name='stock-fvg-positions'),
    path('stock-fvg/<str:variant>/summary/', stock_fvg_summary, name='stock-fvg-summary'),
    path('stock-fvg/<str:variant>/trades/<int:trade_id>/close/', stock_fvg_close_trade,
         name='stock-fvg-close-trade'),

    # Market Data endpoints
    path('market/orderbook/<str:symbol>/', get_order_book, name='orderbook'),

    # Chart Annotations endpoints
    path('chart/annotations/<str:symbol>/', chart_annotations, name='chart-annotations'),
    path('chart/annotations/', chart_annotations, name='chart-annotations-create'),
    path('chart/annotations/<int:annotation_id>/delete/', delete_annotation, name='delete-annotation'),
    path('chart/fib/<str:symbol>/', fibonacci_setup, name='fibonacci-setup'),

    # Push Notifications
    path('push/subscribe/', subscribe_push, name='push-subscribe'),
    path('push/unsubscribe/', unsubscribe_push, name='push-unsubscribe'),
    path('push/status/', push_status, name='push-status'),
    path('public/push/subscribe/', subscribe_push_public, name='push-subscribe-public'),

    # Top-performing symbols (monthly snapshots from Bot Performance / PaperTrade)
    path('top-performers/', top_performers, name='top-performers'),
    path('top-performers/periods/', top_performers_periods, name='top-performers-periods'),

    # Router URLs (includes user-specific paper-trades)
    path('', include(router.urls)),
]


