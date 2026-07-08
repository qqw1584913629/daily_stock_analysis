# -*- coding: utf-8 -*-
"""Daily aggregated data-quality audits for discovery data pipelines."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import json
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, select

from src.storage import DataQualityAuditDaily, DatabaseManager

logger = logging.getLogger(__name__)


@dataclass
class DiscoveryAuditAccumulator:
    """Collect one discovery run's quality metrics before writing them once."""

    audit_date: date = field(default_factory=date.today)
    news_provider: str = "unknown"
    news_total_checked: int = 0
    news_success_count: int = 0
    news_failure_count: int = 0
    news_missing_count: int = 0

    quote_total_checked: int = 0
    quote_success_count: int = 0
    quote_failure_count: int = 0
    quote_missing_count: int = 0
    quote_anomaly_high_low_count: int = 0
    quote_zero_amount_count: int = 0
    quote_st_count: int = 0
    quote_suspended_count: int = 0
    quote_limit_up_count: int = 0
    quote_limit_down_count: int = 0

    daily_total_checked: int = 0
    daily_success_count: int = 0
    daily_failure_count: int = 0
    daily_missing_count: int = 0
    daily_anomaly_high_low_count: int = 0
    daily_zero_amount_count: int = 0
    daily_st_count: int = 0
    daily_suspended_count: int = 0
    daily_limit_up_count: int = 0
    daily_limit_down_count: int = 0

    quote_sources: Dict[str, int] = field(default_factory=dict)
    daily_sources: Dict[str, int] = field(default_factory=dict)

    def record_news_batch(self, items: List[Any], *, provider: str) -> None:
        """Record one FastBull batch scan."""
        self.news_provider = provider or self.news_provider
        self.news_success_count += 1
        self.news_total_checked += len(items)
        for item in items:
            if not getattr(item, "news_id", None) or not getattr(item, "title", None) or not getattr(item, "url", None):
                self.news_missing_count += 1

    def record_news_failure(self, *, provider: str) -> None:
        """Record one failed FastBull request."""
        self.news_provider = provider or self.news_provider
        self.news_failure_count += 1

    def record_quote_result(self, *, candidate: Any, quote: Any, failed: bool = False) -> None:
        """Record one realtime quote fetch result."""
        self.quote_total_checked += 1
        if failed:
            self.quote_failure_count += 1
            return

        if quote is None or not getattr(quote, "has_basic_data", lambda: False)():
            self.quote_missing_count += 1
            return

        self.quote_success_count += 1
        source = getattr(getattr(quote, "source", None), "value", None) or getattr(quote, "source", None) or "unknown"
        self.quote_sources[str(source)] = self.quote_sources.get(str(source), 0) + 1

        high = self._float_or_none(getattr(quote, "high", None))
        low = self._float_or_none(getattr(quote, "low", None))
        amount = self._float_or_none(getattr(quote, "amount", None))
        if high is not None and low is not None and high < low:
            self.quote_anomaly_high_low_count += 1
        if amount is not None and amount <= 0:
            self.quote_zero_amount_count += 1
        if self._is_st_candidate(getattr(candidate, "name", "")):
            self.quote_st_count += 1
        if amount is not None and amount <= 0 and self._float_or_none(getattr(quote, "price", None)) is not None:
            self.quote_suspended_count += 1

        limit_state = self._limit_state(
            code=str(getattr(candidate, "code", "") or ""),
            name=str(getattr(candidate, "name", "") or ""),
            pct_chg=self._float_or_none(getattr(quote, "change_pct", None)),
        )
        if limit_state == "up":
            self.quote_limit_up_count += 1
        elif limit_state == "down":
            self.quote_limit_down_count += 1

    def record_daily_context(self, *, candidate: Any, context: Dict[str, Any]) -> None:
        """Record one daily-bar technical context fetch result."""
        self.daily_total_checked += 1
        if not context:
            self.daily_missing_count += 1
            return

        self.daily_success_count += 1
        source = str(context.get("data_source") or "unknown")
        self.daily_sources[source] = self.daily_sources.get(source, 0) + 1

        high = self._float_or_none(context.get("high"))
        low = self._float_or_none(context.get("low"))
        amount = self._float_or_none(context.get("amount"))
        if high is not None and low is not None and high < low:
            self.daily_anomaly_high_low_count += 1
        if amount is not None and amount <= 0:
            self.daily_zero_amount_count += 1
            self.daily_suspended_count += 1
        if self._is_st_candidate(getattr(candidate, "name", "")):
            self.daily_st_count += 1

        limit_state = self._limit_state(
            code=str(getattr(candidate, "code", "") or ""),
            name=str(getattr(candidate, "name", "") or ""),
            pct_chg=self._float_or_none(context.get("pct_chg")),
        )
        if limit_state == "up":
            self.daily_limit_up_count += 1
        elif limit_state == "down":
            self.daily_limit_down_count += 1

    def flush(self, audit_service: "DataQualityAuditService") -> None:
        """Persist collected audit summaries."""
        if self.news_total_checked or self.news_success_count or self.news_failure_count:
            audit_service.record_summary(
                audit_date=self.audit_date,
                scope="news_discovery",
                provider=self.news_provider or "unknown",
                dataset="fastbull_news",
                total_checked=self.news_total_checked,
                success_count=self.news_success_count,
                failure_count=self.news_failure_count,
                missing_count=self.news_missing_count,
                details={"batch_successes": self.news_success_count},
            )

        if self.quote_total_checked or self.quote_failure_count:
            audit_service.record_summary(
                audit_date=self.audit_date,
                scope="news_discovery",
                provider="realtime_quote",
                dataset="candidate_quote",
                total_checked=self.quote_total_checked,
                success_count=self.quote_success_count,
                failure_count=self.quote_failure_count,
                missing_count=self.quote_missing_count,
                anomaly_high_low_count=self.quote_anomaly_high_low_count,
                zero_amount_count=self.quote_zero_amount_count,
                st_count=self.quote_st_count,
                suspended_count=self.quote_suspended_count,
                limit_up_count=self.quote_limit_up_count,
                limit_down_count=self.quote_limit_down_count,
                details={"sources": dict(self.quote_sources)},
            )

        if self.daily_total_checked or self.daily_failure_count:
            audit_service.record_summary(
                audit_date=self.audit_date,
                scope="news_discovery",
                provider="daily_bar",
                dataset="technical_context",
                total_checked=self.daily_total_checked,
                success_count=self.daily_success_count,
                failure_count=self.daily_failure_count,
                missing_count=self.daily_missing_count,
                anomaly_high_low_count=self.daily_anomaly_high_low_count,
                zero_amount_count=self.daily_zero_amount_count,
                st_count=self.daily_st_count,
                suspended_count=self.daily_suspended_count,
                limit_up_count=self.daily_limit_up_count,
                limit_down_count=self.daily_limit_down_count,
                details={"sources": dict(self.daily_sources)},
            )

    @staticmethod
    def _float_or_none(value: Any) -> Optional[float]:
        """Return a float or None."""
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _is_st_candidate(name: str) -> bool:
        """Return whether a stock name looks like an ST name."""
        upper = str(name or "").upper()
        return "ST" in upper or "*" in upper

    @classmethod
    def _limit_state(cls, *, code: str, name: str, pct_chg: Optional[float]) -> Optional[str]:
        """Infer daily limit states from code/name and percentage move."""
        if pct_chg is None:
            return None
        limit_pct = cls._daily_limit_pct(code=code, name=name)
        if pct_chg >= limit_pct - 0.2:
            return "up"
        if pct_chg <= -(limit_pct - 0.2):
            return "down"
        return None

    @staticmethod
    def _daily_limit_pct(*, code: str, name: str) -> float:
        """Return a rough A-share daily limit percentage."""
        if DiscoveryAuditAccumulator._is_st_candidate(name):
            return 5.0
        if code.startswith(("300", "688")):
            return 20.0
        if code.startswith(("430", "830", "831", "832", "833", "835", "836", "837", "838")):
            return 30.0
        return 10.0


class DataQualityAuditService:
    """Persist and query daily data-quality audit summaries."""

    def __init__(self, db: Optional[DatabaseManager] = None) -> None:
        self.db = db

    def record_summary(
        self,
        *,
        audit_date: date,
        scope: str,
        provider: str,
        dataset: str,
        total_checked: int = 0,
        success_count: int = 0,
        failure_count: int = 0,
        missing_count: int = 0,
        anomaly_high_low_count: int = 0,
        zero_amount_count: int = 0,
        st_count: int = 0,
        suspended_count: int = 0,
        limit_up_count: int = 0,
        limit_down_count: int = 0,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Upsert one aggregated daily audit row."""
        with self._db.session_scope() as session:
            row = session.execute(
                select(DataQualityAuditDaily).where(
                    DataQualityAuditDaily.audit_date == audit_date,
                    DataQualityAuditDaily.scope == scope,
                    DataQualityAuditDaily.provider == provider,
                    DataQualityAuditDaily.dataset == dataset,
                )
            ).scalar_one_or_none()

            if row is None:
                row = DataQualityAuditDaily(
                    audit_date=audit_date,
                    scope=scope,
                    provider=provider,
                    dataset=dataset,
                    details_json=self._dump_json({}),
                )
                session.add(row)

            row.total_checked = int(row.total_checked or 0) + int(total_checked or 0)
            row.success_count = int(row.success_count or 0) + int(success_count or 0)
            row.failure_count = int(row.failure_count or 0) + int(failure_count or 0)
            row.missing_count = int(row.missing_count or 0) + int(missing_count or 0)
            row.anomaly_high_low_count = int(row.anomaly_high_low_count or 0) + int(anomaly_high_low_count or 0)
            row.zero_amount_count = int(row.zero_amount_count or 0) + int(zero_amount_count or 0)
            row.st_count = int(row.st_count or 0) + int(st_count or 0)
            row.suspended_count = int(row.suspended_count or 0) + int(suspended_count or 0)
            row.limit_up_count = int(row.limit_up_count or 0) + int(limit_up_count or 0)
            row.limit_down_count = int(row.limit_down_count or 0) + int(limit_down_count or 0)
            row.details_json = self._dump_json(
                self._merge_details(self._load_json_object(row.details_json), details or {})
            )
            row.updated_at = datetime.now()

    def list_recent(self, *, scope: Optional[str] = None, days: int = 30) -> List[Dict[str, Any]]:
        """Return recent daily audit rows."""
        cutoff = date.today() - timedelta(days=max(1, int(days or 30)) - 1)
        with self._db.session_scope() as session:
            stmt = select(DataQualityAuditDaily).where(DataQualityAuditDaily.audit_date >= cutoff)
            if scope:
                stmt = stmt.where(DataQualityAuditDaily.scope == scope)
            stmt = stmt.order_by(
                desc(DataQualityAuditDaily.audit_date),
                DataQualityAuditDaily.scope,
                DataQualityAuditDaily.provider,
                DataQualityAuditDaily.dataset,
            )
            rows = session.execute(stmt).scalars().all()
            return [self._row_to_dict(row) for row in rows]

    @staticmethod
    def _row_to_dict(row: DataQualityAuditDaily) -> Dict[str, Any]:
        """Convert one ORM row to a JSON-compatible dictionary."""
        success_count = int(row.success_count or 0)
        failure_count = int(row.failure_count or 0)
        request_total = success_count + failure_count
        failure_rate = round(failure_count / request_total * 100, 2) if request_total > 0 else 0.0
        return {
            "audit_date": row.audit_date.isoformat() if row.audit_date else None,
            "scope": row.scope,
            "provider": row.provider,
            "dataset": row.dataset,
            "total_checked": int(row.total_checked or 0),
            "success_count": success_count,
            "failure_count": failure_count,
            "failure_rate": failure_rate,
            "missing_count": int(row.missing_count or 0),
            "anomaly_high_low_count": int(row.anomaly_high_low_count or 0),
            "zero_amount_count": int(row.zero_amount_count or 0),
            "st_count": int(row.st_count or 0),
            "suspended_count": int(row.suspended_count or 0),
            "limit_up_count": int(row.limit_up_count or 0),
            "limit_down_count": int(row.limit_down_count or 0),
            "details": DataQualityAuditService._load_json_object(row.details_json),
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }

    @staticmethod
    def _merge_details(current: Dict[str, Any], incoming: Dict[str, Any]) -> Dict[str, Any]:
        """Merge audit details, summing nested numeric counters when possible."""
        merged = dict(current)
        for key, value in incoming.items():
            existing = merged.get(key)
            if isinstance(existing, dict) and isinstance(value, dict):
                merged[key] = DataQualityAuditService._merge_details(existing, value)
            elif isinstance(existing, (int, float)) and isinstance(value, (int, float)):
                merged[key] = existing + value
            else:
                merged[key] = value
        return merged

    @staticmethod
    def _dump_json(value: Any) -> str:
        """Serialize JSON details."""
        return json.dumps(value if value is not None else {}, ensure_ascii=False, sort_keys=True)

    @staticmethod
    def _load_json_object(payload: Optional[str]) -> Dict[str, Any]:
        """Parse a JSON object."""
        if not payload:
            return {}
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            return {}
        return dict(data) if isinstance(data, dict) else {}

    @property
    def _db(self) -> DatabaseManager:
        """Return a live database manager lazily."""
        return self.db or DatabaseManager.get_instance()
