# -*- coding: utf-8 -*-
"""CLI handler for discovery signal snapshot backtests."""

import json
import logging

from src.config import Config
from src.news_intel.discovery_backtest import DiscoveryBacktestService

logger = logging.getLogger(__name__)


def handle(args, config: Config) -> int:
    """Run discovery snapshot backtests."""
    service = DiscoveryBacktestService(config=config)
    payload = service.run_backtest(
        days=args.discover_backtest_days,
        horizon_days=args.discover_backtest_horizon,
        limit=args.discover_backtest_limit,
        code=args.discover_backtest_code,
        actionable_only=True,
        entry_delay_days=args.discover_backtest_entry_delay,
        min_hold_days=args.discover_backtest_min_hold_days,
        fill_mode=args.discover_backtest_fill_mode,
        slippage_bps=args.discover_backtest_slippage_bps,
        commission_bps=args.discover_backtest_commission_bps,
        stamp_tax_bps=args.discover_backtest_stamp_tax_bps,
        dedupe_same_day=args.discover_backtest_dedupe,
        signal_expiry_days=args.discover_backtest_signal_expiry_days,
        max_concurrent_positions=args.discover_backtest_max_positions,
        max_new_positions_per_day=args.discover_backtest_max_new_positions_per_day,
        max_position_pct=args.discover_backtest_max_position_pct,
        max_industry_position_pct=args.discover_backtest_max_industry_position_pct,
        reduce_after_losses=args.discover_backtest_reduce_after_losses,
        reduced_position_pct=args.discover_backtest_reduced_position_pct,
        weak_market_max_total_exposure_pct=args.discover_backtest_weak_market_max_total_exposure_pct,
        weak_market_max_position_pct=args.discover_backtest_weak_market_max_position_pct,
        weak_market_skip_entries=args.discover_backtest_weak_market_skip_entries,
    )
    logger.info(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0
