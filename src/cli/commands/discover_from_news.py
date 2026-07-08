# -*- coding: utf-8 -*-
"""CLI handler for news-driven stock discovery."""

import json
import logging

from src.config import Config
from src.news_intel.discovery import NewsDrivenDiscoveryService, discovery_result_to_dict

logger = logging.getLogger(__name__)


def handle(args, config: Config) -> int:
    """Run news-driven stock discovery."""
    logger.info("Mode: news-driven stock discovery")
    service = NewsDrivenDiscoveryService(config=config)
    market_confirm = (
        config.news_discovery_include_market
        if getattr(args, "market_confirm", None) is None
        else bool(args.market_confirm)
    )
    result = service.discover(
        limit=args.news_limit if args.news_limit is not None else config.news_discovery_default_limit,
        top_n=args.discover_top_n or config.news_discovery_default_top_n,
        feed_mode=args.feed_mode,
        include_market=market_confirm,
    )
    payload = discovery_result_to_dict(result)
    logger.info(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0
