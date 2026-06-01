"""
Report mapper - unified schema-to-model conversion.

Centralizes the duplicated AnalysisReport / ReportMeta / ReportSummary / etc.
construction that was spread across api/v1/endpoints/analysis.py and history.py.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from api.v1.schemas.history import (
    AnalysisReport,
    ReportDetails,
    ReportMeta,
    ReportStrategy,
    ReportSummary,
)
from src.utils.data_processing import normalize_model_used


def build_report_meta(record: Dict[str, Any]) -> ReportMeta:
    """Build ReportMeta from DB record dict."""
    context_snapshot = record.get("context_snapshot") or {}
    current_price = None
    change_pct = None

    enhanced_context = context_snapshot.get("enhanced_context") or {}
    realtime = enhanced_context.get("realtime") or {}
    current_price = realtime.get("price")
    change_pct = realtime.get("change_pct") or realtime.get("change_60d")

    if current_price is None:
        realtime_quote_raw = context_snapshot.get("realtime_quote_raw") or {}
        current_price = realtime_quote_raw.get("price")
        change_pct = change_pct or realtime_quote_raw.get("change_pct") or realtime_quote_raw.get("pct_chg")

    return ReportMeta(
        id=record.get("id"),
        query_id=record.get("query_id", ""),
        stock_code=record.get("stock_code", ""),
        stock_name=record.get("stock_name"),
        report_type=record.get("report_type"),
        created_at=record.get("created_at"),
        current_price=current_price,
        change_pct=change_pct,
        model_used=normalize_model_used(record.get("model_used")),
    )


def build_report_summary(record: Dict[str, Any]) -> ReportSummary:
    """Build ReportSummary from DB record dict."""
    return ReportSummary(
        analysis_summary=record.get("analysis_summary"),
        operation_advice=record.get("operation_advice"),
        trend_prediction=record.get("trend_prediction"),
        sentiment_score=record.get("sentiment_score"),
        sentiment_label=record.get("sentiment_label"),
    )


def build_report_strategy(record: Dict[str, Any]) -> ReportStrategy:
    """Build ReportStrategy from DB record dict."""
    return ReportStrategy(
        ideal_buy=record.get("ideal_buy"),
        secondary_buy=record.get("secondary_buy"),
        stop_loss=record.get("stop_loss"),
        take_profit=record.get("take_profit"),
    )


def build_report_details(record: Dict[str, Any]) -> ReportDetails:
    """Build ReportDetails from DB record dict."""
    return ReportDetails(
        news_content=record.get("news_content"),
        raw_result=record.get("raw_result"),
        context_snapshot=record.get("context_snapshot"),
    )


def build_analysis_report(record: Dict[str, Any]) -> AnalysisReport:
    """
    Build a complete AnalysisReport from a DB record.

    Args:
        record: A dict from the analysis_history table (via HistoryService).

    Returns:
        Fully populated AnalysisReport.
    """
    return AnalysisReport(
        meta=build_report_meta(record),
        summary=build_report_summary(record),
        strategy=build_report_strategy(record),
        details=build_report_details(record),
    )