# -*- coding: utf-8 -*-
"""CLI handler for news intelligence modes."""
import logging

from src.config import Config

logger = logging.getLogger(__name__)


def handle(args, config: Config) -> int:
    """Run news intelligence in continuous, single-pass, or backfill mode."""
    logger.info("Mode: news intelligence")
    from src.analyzer import get_analyzer
    from src.news_intel.service import NewsIntelService
    from src.notification import NotificationService
    from src.storage import get_db

    db_manager = get_db()
    analyzer = get_analyzer()
    notification_service = NotificationService() if not args.no_notify else None

    service = NewsIntelService(
        config=config,
        db_manager=db_manager,
        analyzer=analyzer,
        notification_service=notification_service,
    )

    if args.news_intel_backfill:
        signals = service.backfill(args.news_intel_backfill)
        logger.info("News intelligence backfill complete: %s signals", len(signals))
        return 0

    if args.news_intel_once:
        signals = service.run_once()
        logger.info("News intelligence single pass complete: %s signals", len(signals))
        return 0

    logger.info("News intelligence continuous mode; poll interval: %ss", service.poll_interval)
    service.run()
    return 0
