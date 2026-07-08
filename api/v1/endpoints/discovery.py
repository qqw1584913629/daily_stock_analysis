# -*- coding: utf-8 -*-
"""News-driven discovery API endpoints."""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from api.deps import get_config_dep
from api.v1.schemas.discovery import DiscoveryResponse
from src.config import Config
from src.news_intel.discovery import NewsDrivenDiscoveryService, discovery_result_to_dict

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "/news",
    response_model=DiscoveryResponse,
    summary="Discover stock candidates from FastBull express news",
)
def discover_from_news(
    limit: int = Query(0, ge=0, le=50000, description="Cached news scan limit; 0 scans all local 7-day news"),
    top_n: int = Query(20, ge=1, le=100),
    feed_mode: str = Query("all", pattern="^(all|recommend)$"),
    include_market: Optional[bool] = Query(None),
    timestamp: Optional[int] = Query(None),
    config: Config = Depends(get_config_dep),
) -> DiscoveryResponse:
    """Run the FastBull news-driven discovery pipeline."""
    try:
        service = NewsDrivenDiscoveryService(config=config)
        analysis_limit = limit
        if timestamp is None and limit == 100 and config.news_discovery_default_limit == 0:
            analysis_limit = 0
        result = service.discover(
            limit=analysis_limit,
            top_n=top_n,
            feed_mode=feed_mode,
            include_market=config.news_discovery_include_market if include_market is None else include_market,
            timestamp=timestamp,
        )
        return DiscoveryResponse(**discovery_result_to_dict(result))
    except Exception as exc:
        logger.exception("News discovery failed")
        raise HTTPException(
            status_code=500,
            detail={
                "error": "news_discovery_failed",
                "message": str(exc),
            },
        ) from exc
