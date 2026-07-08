# -*- coding: utf-8 -*-
"""Research dashboard metrics for the news-driven discovery system."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence

from src.config import Config, get_config
from src.news_intel.discovery_backtest import DiscoveryBacktestService
from src.news_intel.discovery_snapshot_store import DiscoverySignalSnapshotStore


class DiscoveryResearchDashboardService:
    """Build aggregated research metrics from stored discovery signals."""

    def __init__(
        self,
        config: Optional[Config] = None,
        *,
        snapshot_store: Optional[DiscoverySignalSnapshotStore] = None,
        backtest_service: Optional[DiscoveryBacktestService] = None,
    ) -> None:
        self.config = config or get_config()
        self.snapshot_store = snapshot_store or DiscoverySignalSnapshotStore(
            getattr(self.config, "news_discovery_snapshot_path", "data/news/discovery_signal_snapshots.jsonl")
        )
        self.backtest_service = backtest_service or DiscoveryBacktestService(
            config=self.config,
            snapshot_store=self.snapshot_store,
        )

    def build_dashboard(
        self,
        *,
        days: int = 30,
        limit: int = 5000,
        horizon_days: int = 5,
    ) -> Dict[str, Any]:
        """Build research metrics for recent discovery signals."""
        recent_rows = self.snapshot_store.load_recent(days=days, limit=limit, actionable_only=False)
        today = datetime.now().date().isoformat()
        today_rows = [row for row in recent_rows if str(row.get("generated_at") or "")[:10] == today]
        backtest = self.backtest_service.run_backtest(
            days=days,
            horizon_days=horizon_days,
            limit=limit,
            actionable_only=False,
        )
        completed = [
            item
            for item in backtest.get("items", [])
            if item.get("status") == "completed" and item.get("simulated_return_pct") is not None
        ]
        return {
            "generated_at": datetime.now().isoformat(),
            "days": days,
            "today_signal_count": len(today_rows),
            "today_decision_distribution": self._decision_distribution(today_rows),
            "backtest_overview": self._backtest_overview(backtest, horizon_days=horizon_days),
            "portfolio_summary": dict(backtest.get("portfolio_summary", {}) or {}),
            "rule_summaries": list(backtest.get("rule_summaries", [])),
            "event_type_effectiveness": self._aggregate_event_types(completed),
            "mapping_source_effectiveness": self._aggregate_mapping_sources(completed),
        }

    @staticmethod
    def _decision_distribution(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Group today's signals into buy / wait / avoid buckets."""
        grouped: Dict[str, int] = {"buy": 0, "wait": 0, "avoid": 0}
        for row in rows:
            decision = str(row.get("decision_signal") or "")
            if decision == "buy":
                grouped["buy"] += 1
            elif decision == "avoid":
                grouped["avoid"] += 1
            else:
                grouped["wait"] += 1
        return [{"bucket": key, "count": value} for key, value in grouped.items()]

    @staticmethod
    def _aggregate_event_types(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Summarize backtest outcomes by event type."""
        grouped: Dict[str, List[float]] = defaultdict(list)
        for row in rows:
            event_types = list(row.get("event_types") or [])
            if not event_types:
                grouped["unknown"].append(float(row["simulated_return_pct"]))
                continue
            for event_type in dict.fromkeys(str(item) for item in event_types if item):
                grouped[event_type].append(float(row["simulated_return_pct"]))
        return DiscoveryResearchDashboardService._effectiveness_rows(grouped)

    @staticmethod
    def _aggregate_mapping_sources(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Summarize backtest outcomes by mapping source."""
        grouped: Dict[str, List[float]] = defaultdict(list)
        for row in rows:
            source = str(row.get("mapping_source") or "unknown")
            grouped[source].append(float(row["simulated_return_pct"]))

        results = DiscoveryResearchDashboardService._effectiveness_rows(grouped)
        for item in results:
            returns = grouped.get(str(item["key"]), [])
            false_positives = [value for value in returns if value <= 0]
            item["false_positive_rate"] = (
                round(len(false_positives) / len(returns) * 100, 2) if returns else None
            )
        return results

    @staticmethod
    def _effectiveness_rows(grouped: Dict[str, List[float]]) -> List[Dict[str, Any]]:
        """Convert grouped return lists into stable dashboard rows."""
        rows: List[Dict[str, Any]] = []
        for key, returns in grouped.items():
            wins = [value for value in returns if value > 0]
            rows.append(
                {
                    "key": key,
                    "signals": len(returns),
                    "win_rate": round(len(wins) / len(returns) * 100, 2) if returns else None,
                    "avg_return_pct": round(sum(returns) / len(returns), 2) if returns else None,
                }
            )
        rows.sort(key=lambda item: (item["signals"], item.get("avg_return_pct") or 0.0), reverse=True)
        return rows

    @staticmethod
    def _backtest_overview(backtest: Dict[str, Any], *, horizon_days: int) -> Dict[str, Any]:
        """Expose the dashboard-relevant backtest summary without per-trade payloads."""
        return {
            "engine_version": str(backtest.get("engine_version") or ""),
            "snapshot_count": int(backtest.get("snapshot_count") or 0),
            "deduped_snapshot_count": int(backtest.get("deduped_snapshot_count") or 0),
            "duplicate_dropped_count": int(backtest.get("duplicate_dropped_count") or 0),
            "evaluated_count": int(backtest.get("evaluated_count") or 0),
            "completed_count": int(backtest.get("completed_count") or 0),
            "accepted_count": int(backtest.get("accepted_count") or 0),
            "horizon_days": int(backtest.get("horizon_days") or horizon_days),
            "assumptions": dict(backtest.get("assumptions", {}) or {}),
            "status_counts": dict(backtest.get("status_counts", {}) or {}),
        }
