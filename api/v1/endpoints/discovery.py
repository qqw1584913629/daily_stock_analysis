# -*- coding: utf-8 -*-
"""News-driven discovery API endpoints."""

from datetime import datetime
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from api.deps import get_config_dep
from api.v1.schemas.discovery import (
    DataQualityAuditResponse,
    DiscoveryBacktestResponse,
    DiscoveryDashboardResponse,
    DiscoveryResponse,
)
from src.config import Config
from src.news_intel.data_quality_audit import DataQualityAuditService
from src.news_intel.discovery_backtest import DiscoveryBacktestService
from src.news_intel.discovery_dashboard import DiscoveryResearchDashboardService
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


@router.get(
    "/backtest",
    response_model=DiscoveryBacktestResponse,
    summary="Backtest stored news discovery signal snapshots",
)
def backtest_discovery_signals(
    days: int = Query(30, ge=1, le=365),
    horizon_days: int = Query(5, ge=1, le=60),
    limit: int = Query(1000, ge=1, le=20000),
    code: Optional[str] = Query(None),
    actionable_only: bool = Query(True),
    entry_delay_days: Optional[int] = Query(None, ge=0, le=10),
    min_hold_days: Optional[int] = Query(None, ge=0, le=20),
    fill_mode: Optional[str] = Query(None, pattern="^(trigger|close|next_open)$"),
    slippage_bps: Optional[float] = Query(None, ge=0, le=100),
    commission_bps: Optional[float] = Query(None, ge=0, le=100),
    stamp_tax_bps: Optional[float] = Query(None, ge=0, le=200),
    dedupe_same_day: Optional[bool] = Query(None),
    signal_expiry_days: Optional[int] = Query(None, ge=0, le=20),
    max_concurrent_positions: Optional[int] = Query(None, ge=0, le=100),
    max_new_positions_per_day: Optional[int] = Query(None, ge=0, le=50),
    max_position_pct: Optional[int] = Query(None, ge=0, le=100),
    max_industry_position_pct: Optional[int] = Query(None, ge=0, le=100),
    reduce_after_losses: Optional[int] = Query(None, ge=0, le=20),
    reduced_position_pct: Optional[int] = Query(None, ge=0, le=100),
    weak_market_max_total_exposure_pct: Optional[int] = Query(None, ge=0, le=100),
    weak_market_max_position_pct: Optional[int] = Query(None, ge=0, le=100),
    weak_market_skip_entries: Optional[bool] = Query(None),
    config: Config = Depends(get_config_dep),
) -> DiscoveryBacktestResponse:
    """Run discovery-specific backtests grouped by rule_id."""
    try:
        service = DiscoveryBacktestService(config=config)
        payload = service.run_backtest(
            days=days,
            horizon_days=horizon_days,
            limit=limit,
            code=code,
            actionable_only=actionable_only,
            entry_delay_days=entry_delay_days,
            min_hold_days=min_hold_days,
            fill_mode=fill_mode,
            slippage_bps=slippage_bps,
            commission_bps=commission_bps,
            stamp_tax_bps=stamp_tax_bps,
            dedupe_same_day=dedupe_same_day,
            signal_expiry_days=signal_expiry_days,
            max_concurrent_positions=max_concurrent_positions,
            max_new_positions_per_day=max_new_positions_per_day,
            max_position_pct=max_position_pct,
            max_industry_position_pct=max_industry_position_pct,
            reduce_after_losses=reduce_after_losses,
            reduced_position_pct=reduced_position_pct,
            weak_market_max_total_exposure_pct=weak_market_max_total_exposure_pct,
            weak_market_max_position_pct=weak_market_max_position_pct,
            weak_market_skip_entries=weak_market_skip_entries,
        )
        return DiscoveryBacktestResponse(**payload)
    except Exception as exc:
        logger.exception("Discovery backtest failed")
        raise HTTPException(
            status_code=500,
            detail={
                "error": "discovery_backtest_failed",
                "message": str(exc),
            },
        ) from exc


@router.get(
    "/data-quality",
    response_model=DataQualityAuditResponse,
    summary="Recent aggregated data-quality audits for discovery data sources",
)
def get_discovery_data_quality(
    days: int = Query(30, ge=1, le=365),
) -> DataQualityAuditResponse:
    """Return recent data-quality audit rows for discovery data pipelines."""
    try:
        service = DataQualityAuditService()
        items = service.list_recent(scope="news_discovery", days=days)
        return DataQualityAuditResponse(
            generated_at=datetime.now().isoformat(),
            days=days,
            items=items,
        )
    except Exception as exc:
        logger.exception("Discovery data-quality query failed")
        raise HTTPException(
            status_code=500,
            detail={
                "error": "discovery_data_quality_failed",
                "message": str(exc),
            },
        ) from exc


@router.get(
    "/dashboard",
    response_model=DiscoveryDashboardResponse,
    summary="Research dashboard metrics for discovery signals",
)
def get_discovery_dashboard(
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(5000, ge=1, le=50000),
    horizon_days: int = Query(5, ge=1, le=60),
    config: Config = Depends(get_config_dep),
) -> DiscoveryDashboardResponse:
    """Return recent discovery dashboard metrics for research and rule tuning."""
    try:
        service = DiscoveryResearchDashboardService(config=config)
        payload = service.build_dashboard(days=days, limit=limit, horizon_days=horizon_days)
        return DiscoveryDashboardResponse(**payload)
    except Exception as exc:
        logger.exception("Discovery dashboard failed")
        raise HTTPException(
            status_code=500,
            detail={
                "error": "discovery_dashboard_failed",
                "message": str(exc),
            },
        ) from exc
