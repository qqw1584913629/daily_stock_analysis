# -*- coding: utf-8 -*-
"""CLI handler for golden-cross/death-cross full-market screening."""
import logging

from src.config import Config

logger = logging.getLogger(__name__)


def handle(args, config: Config) -> int:
    """Run golden-cross/death-cross screening and optionally send the report."""
    logger.info("Mode: golden-cross/death-cross screening")
    from src.golden_cross_screener import GoldenCrossScreener
    from src.notification import NotificationService

    screener = GoldenCrossScreener(config)

    if args.ma_long is not None:
        config.golden_cross_ma_long = args.ma_long
        screener.ma_long = args.ma_long
    if args.lookback is not None:
        config.golden_cross_lookback_days = args.lookback
        screener.lookback_days = args.lookback
    if args.golden_min_score is not None:
        config.golden_cross_min_score = args.golden_min_score
        screener.min_score = args.golden_min_score
    if args.golden_top_n is not None:
        config.golden_cross_top_n = args.golden_top_n
        screener.top_n = args.golden_top_n

    signals = screener.scan_market()
    signal_type = args.signal_type if args.signal_type and args.signal_type != 'all' else None
    filtered_signals = screener.filter_signals(
        signals,
        min_score=screener.min_score,
        top_n=screener.top_n,
        signal_type=signal_type,
    )
    report = screener.generate_report(filtered_signals)
    logger.info(f"\n{report}")

    if not args.no_notify:
        notifier = NotificationService()
        if notifier.is_available():
            if notifier.send(report):
                logger.info("Golden-cross report sent")
            else:
                logger.warning("Golden-cross report send failed")
        else:
            logger.warning("Notification service is unavailable; skipping send")

    return 0
