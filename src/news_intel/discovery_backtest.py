# -*- coding: utf-8 -*-
"""Backtest service for news discovery signal snapshots."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple

from data_provider.base import DataFetcherManager
from src.config import Config, get_config
from src.news_intel.discovery_snapshot_store import DiscoverySignalSnapshotStore

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DiscoveryBacktestBar:
    """Daily OHLC bar used by discovery backtests."""

    date: date
    open: Optional[float]
    high: Optional[float]
    low: Optional[float]
    close: Optional[float]


@dataclass(frozen=True)
class DiscoveryBacktestAssumptions:
    """Execution assumptions for the discovery-specific backtest engine."""

    entry_delay_days: int = 1
    min_hold_days: int = 1
    fill_mode: str = "trigger"
    slippage_bps: float = 8.0
    commission_bps: float = 3.0
    stamp_tax_bps: float = 10.0
    dedupe_same_day: bool = True
    signal_expiry_days: int = 0
    max_concurrent_positions: int = 5
    max_new_positions_per_day: int = 3
    max_position_pct: int = 20
    max_industry_position_pct: int = 30
    reduce_after_losses: int = 2
    reduced_position_pct: int = 10
    weak_market_max_total_exposure_pct: int = 30
    weak_market_max_position_pct: int = 10
    weak_market_skip_entries: bool = False


@dataclass(frozen=True)
class DiscoveryEntryFill:
    """Resolved fill outcome for one discovery signal."""

    status: str
    fill_index: Optional[int] = None
    qualifying_date: Optional[str] = None
    entry_date: Optional[str] = None
    entry_price: Optional[float] = None
    fill_reason: str = ""


@dataclass(frozen=True)
class PortfolioOpenTrade:
    """One accepted open trade tracked by the portfolio overlay."""

    code: str
    primary_sector: str
    allocated_position_pct: int
    exit_date: Optional[date]
    portfolio_return_contribution_pct: float
    is_weak_market: bool = False


class DiscoveryBacktestService:
    """Run rule-level backtests for discovery signal snapshots."""

    ENGINE_VERSION = "discovery_v3"
    VALID_FILL_MODES = {"trigger", "close", "next_open"}

    def __init__(
        self,
        config: Optional[Config] = None,
        *,
        snapshot_store: Optional[DiscoverySignalSnapshotStore] = None,
        fetcher_manager: Optional[DataFetcherManager] = None,
    ) -> None:
        self.config = config or get_config()
        self.snapshot_store = snapshot_store or DiscoverySignalSnapshotStore(
            getattr(self.config, "news_discovery_snapshot_path", "data/news/discovery_signal_snapshots.jsonl")
        )
        self.fetcher_manager = fetcher_manager or DataFetcherManager()

    def run_backtest(
        self,
        *,
        days: int = 30,
        horizon_days: int = 5,
        limit: int = 1000,
        code: Optional[str] = None,
        actionable_only: bool = True,
        entry_delay_days: Optional[int] = None,
        min_hold_days: Optional[int] = None,
        fill_mode: Optional[str] = None,
        slippage_bps: Optional[float] = None,
        commission_bps: Optional[float] = None,
        stamp_tax_bps: Optional[float] = None,
        dedupe_same_day: Optional[bool] = None,
        signal_expiry_days: Optional[int] = None,
        max_concurrent_positions: Optional[int] = None,
        max_new_positions_per_day: Optional[int] = None,
        max_position_pct: Optional[int] = None,
        max_industry_position_pct: Optional[int] = None,
        reduce_after_losses: Optional[int] = None,
        reduced_position_pct: Optional[int] = None,
        weak_market_max_total_exposure_pct: Optional[int] = None,
        weak_market_max_position_pct: Optional[int] = None,
        weak_market_skip_entries: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Backtest recent discovery snapshots and group metrics by rule_id."""
        assumptions = self._build_assumptions(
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
        raw_snapshots = self.snapshot_store.load_recent(
            days=days,
            limit=limit,
            code=code,
            actionable_only=actionable_only,
        )
        snapshots = self._dedupe_snapshots(raw_snapshots, assumptions=assumptions)
        prefetched_bars = self._prefetch_daily_bars(
            snapshots,
            horizon_days=horizon_days,
            assumptions=assumptions,
        )

        results: List[Dict[str, Any]] = []
        for snapshot in snapshots:
            result = self._evaluate_snapshot(
                snapshot,
                horizon_days=horizon_days,
                assumptions=assumptions,
                prefetched_bars=prefetched_bars,
            )
            self._apply_portfolio_defaults(result)
            results.append(result)

        portfolio_summary = self._apply_portfolio_constraints(results, assumptions=assumptions)
        completed = [item for item in results if item.get("status") == "completed"]
        accepted = [item for item in completed if item.get("portfolio_included")]
        return {
            "engine_version": self.ENGINE_VERSION,
            "generated_at": datetime.now().isoformat(),
            "snapshot_count": len(raw_snapshots),
            "deduped_snapshot_count": len(snapshots),
            "duplicate_dropped_count": max(0, len(raw_snapshots) - len(snapshots)),
            "evaluated_count": len(results),
            "completed_count": len(completed),
            "accepted_count": len(accepted),
            "horizon_days": horizon_days,
            "days": days,
            "assumptions": asdict(assumptions),
            "status_counts": self._status_counts(results),
            "portfolio_summary": portfolio_summary,
            "rule_summaries": self._summarize_by_rule(results),
            "items": results,
        }

    def _build_assumptions(
        self,
        *,
        entry_delay_days: Optional[int],
        min_hold_days: Optional[int],
        fill_mode: Optional[str],
        slippage_bps: Optional[float],
        commission_bps: Optional[float],
        stamp_tax_bps: Optional[float],
        dedupe_same_day: Optional[bool],
        signal_expiry_days: Optional[int],
        max_concurrent_positions: Optional[int],
        max_new_positions_per_day: Optional[int],
        max_position_pct: Optional[int],
        max_industry_position_pct: Optional[int],
        reduce_after_losses: Optional[int],
        reduced_position_pct: Optional[int],
        weak_market_max_total_exposure_pct: Optional[int],
        weak_market_max_position_pct: Optional[int],
        weak_market_skip_entries: Optional[bool],
    ) -> DiscoveryBacktestAssumptions:
        """Resolve runtime assumptions from explicit args or config defaults."""
        resolved_fill_mode = str(
            fill_mode or getattr(self.config, "news_discovery_backtest_fill_mode", "trigger") or "trigger"
        ).strip().lower()
        if resolved_fill_mode not in self.VALID_FILL_MODES:
            resolved_fill_mode = "trigger"

        return DiscoveryBacktestAssumptions(
            entry_delay_days=max(
                0,
                int(
                    entry_delay_days
                    if entry_delay_days is not None
                    else getattr(self.config, "news_discovery_backtest_entry_delay_days", 1)
                ),
            ),
            min_hold_days=max(
                0,
                int(
                    min_hold_days
                    if min_hold_days is not None
                    else getattr(self.config, "news_discovery_backtest_min_hold_days", 1)
                ),
            ),
            fill_mode=resolved_fill_mode,
            slippage_bps=max(
                0.0,
                float(
                    slippage_bps
                    if slippage_bps is not None
                    else getattr(self.config, "news_discovery_backtest_slippage_bps", 8.0)
                ),
            ),
            commission_bps=max(
                0.0,
                float(
                    commission_bps
                    if commission_bps is not None
                    else getattr(self.config, "news_discovery_backtest_commission_bps", 3.0)
                ),
            ),
            stamp_tax_bps=max(
                0.0,
                float(
                    stamp_tax_bps
                    if stamp_tax_bps is not None
                    else getattr(self.config, "news_discovery_backtest_stamp_tax_bps", 10.0)
                ),
            ),
            dedupe_same_day=(
                bool(dedupe_same_day)
                if dedupe_same_day is not None
                else bool(getattr(self.config, "news_discovery_backtest_dedupe_same_day", True))
            ),
            signal_expiry_days=max(
                0,
                int(
                    signal_expiry_days
                    if signal_expiry_days is not None
                    else getattr(self.config, "news_discovery_backtest_signal_expiry_days", 0)
                ),
            ),
            max_concurrent_positions=max(
                0,
                int(
                    max_concurrent_positions
                    if max_concurrent_positions is not None
                    else getattr(self.config, "news_discovery_backtest_max_concurrent_positions", 5)
                ),
            ),
            max_new_positions_per_day=max(
                0,
                int(
                    max_new_positions_per_day
                    if max_new_positions_per_day is not None
                    else getattr(self.config, "news_discovery_backtest_max_new_positions_per_day", 3)
                ),
            ),
            max_position_pct=max(
                0,
                int(
                    max_position_pct
                    if max_position_pct is not None
                    else getattr(self.config, "news_discovery_backtest_max_position_pct", 20)
                ),
            ),
            max_industry_position_pct=max(
                0,
                int(
                    max_industry_position_pct
                    if max_industry_position_pct is not None
                    else getattr(self.config, "news_discovery_backtest_max_industry_position_pct", 30)
                ),
            ),
            reduce_after_losses=max(
                0,
                int(
                    reduce_after_losses
                    if reduce_after_losses is not None
                    else getattr(self.config, "news_discovery_backtest_reduce_after_losses", 2)
                ),
            ),
            reduced_position_pct=max(
                0,
                int(
                    reduced_position_pct
                    if reduced_position_pct is not None
                    else getattr(self.config, "news_discovery_backtest_reduced_position_pct", 10)
                ),
            ),
            weak_market_max_total_exposure_pct=max(
                0,
                int(
                    weak_market_max_total_exposure_pct
                    if weak_market_max_total_exposure_pct is not None
                    else getattr(self.config, "news_discovery_backtest_weak_market_max_total_exposure_pct", 30)
                ),
            ),
            weak_market_max_position_pct=max(
                0,
                int(
                    weak_market_max_position_pct
                    if weak_market_max_position_pct is not None
                    else getattr(self.config, "news_discovery_backtest_weak_market_max_position_pct", 10)
                ),
            ),
            weak_market_skip_entries=(
                bool(weak_market_skip_entries)
                if weak_market_skip_entries is not None
                else bool(getattr(self.config, "news_discovery_backtest_weak_market_skip_entries", False))
            ),
        )

    def _evaluate_snapshot(
        self,
        snapshot: Dict[str, Any],
        *,
        horizon_days: int,
        assumptions: DiscoveryBacktestAssumptions,
        prefetched_bars: Optional[Dict[str, List[DiscoveryBacktestBar]]] = None,
    ) -> Dict[str, Any]:
        """Evaluate one stored discovery snapshot."""
        code = str(snapshot.get("code") or "")
        generated_at = self._parse_datetime(snapshot.get("generated_at"))
        snapshot_context = self._snapshot_payload_context(snapshot, horizon_days=horizon_days)
        if not code or generated_at is None:
            return self._base_result(snapshot, status="invalid_snapshot", **snapshot_context)

        if snapshot.get("backtest_signal") != "long":
            return self._base_result(snapshot, status="cash_signal", simulated_return_pct=0.0, **snapshot_context)

        signal_expiry_days = self._resolve_signal_expiry_days(snapshot, assumptions)
        signal_date = generated_at.date()
        completion_date = self._window_completion_date(
            signal_date=signal_date,
            signal_expiry_days=signal_expiry_days,
            horizon_days=horizon_days,
            assumptions=assumptions,
        )
        if completion_date > date.today():
            return self._base_result(
                snapshot,
                status="pending_forward_window",
                signal_expiry_days=signal_expiry_days,
                pending_until=completion_date.isoformat(),
                **snapshot_context,
            )
        lookahead_days = self._required_lookahead_days(
            signal_expiry_days=signal_expiry_days,
            horizon_days=horizon_days,
            assumptions=assumptions,
        )
        try:
            bars = self._load_forward_bars(
                code,
                signal_date,
                lookahead_days=lookahead_days,
                prefetched_bars=(prefetched_bars or {}).get(code),
            )
        except Exception as exc:
            logger.warning("Discovery backtest data load failed for %s: %s", code, exc)
            return self._base_result(
                snapshot,
                status="data_unavailable",
                signal_expiry_days=signal_expiry_days,
                error=str(exc),
                **snapshot_context,
            )

        if not bars:
            return self._base_result(
                snapshot,
                status="data_unavailable",
                signal_expiry_days=signal_expiry_days,
                **snapshot_context,
            )

        fill = self._find_entry_fill(
            snapshot,
            bars,
            assumptions=assumptions,
            signal_expiry_days=signal_expiry_days,
        )
        if fill.status != "filled" or fill.fill_index is None or fill.entry_price is None:
            return self._base_result(
                snapshot,
                status=fill.status,
                signal_expiry_days=signal_expiry_days,
                qualifying_date=fill.qualifying_date,
                fill_reason=fill.fill_reason or None,
                **snapshot_context,
            )

        stop_loss = self._float_or_none(self._trade_plan_value(snapshot, "stop_loss"))
        take_profit = self._float_or_none(self._trade_plan_value(snapshot, "take_profit"))
        evaluation = self._simulate_exit(
            snapshot=snapshot,
            entry_price=fill.entry_price,
            forward_bars=bars[fill.fill_index :],
            stop_loss=stop_loss,
            take_profit=take_profit,
            time_stop_days=int(snapshot_context.get("time_stop_days") or signal_expiry_days or horizon_days or 1),
            signal_invalidation_price=self._float_or_none(snapshot_context.get("signal_invalidation_price")),
            assumptions=assumptions,
            horizon_days=horizon_days,
        )
        status = str(evaluation.pop("status", "completed"))
        return {
            **self._base_result(snapshot, status=status, **snapshot_context),
            "signal_expiry_days": signal_expiry_days,
            "qualifying_date": fill.qualifying_date,
            "entry_date": fill.entry_date,
            "entry_price": fill.entry_price,
            "fill_reason": fill.fill_reason or None,
            **evaluation,
        }

    @staticmethod
    def _required_lookahead_days(
        *,
        signal_expiry_days: int,
        horizon_days: int,
        assumptions: DiscoveryBacktestAssumptions,
    ) -> int:
        """Calculate a forward window that safely covers entry and exit logic."""
        return max(
            (
                assumptions.entry_delay_days
                + assumptions.min_hold_days
                + signal_expiry_days
                + horizon_days
                + 10
            )
            * 3,
            40,
        )

    @staticmethod
    def _window_completion_date(
        *,
        signal_date: date,
        signal_expiry_days: int,
        horizon_days: int,
        assumptions: DiscoveryBacktestAssumptions,
    ) -> date:
        """Estimate when a signal's full replay window becomes observable."""
        return signal_date + timedelta(
            days=(
                assumptions.entry_delay_days
                + max(1, signal_expiry_days)
                + max(assumptions.min_hold_days, horizon_days)
            )
        )

    def _prefetch_daily_bars(
        self,
        snapshots: Sequence[Dict[str, Any]],
        *,
        horizon_days: int,
        assumptions: DiscoveryBacktestAssumptions,
    ) -> Dict[str, List[DiscoveryBacktestBar]]:
        """Prefetch reusable daily-bar windows once per stock code."""
        code_windows: Dict[str, Tuple[date, date]] = {}
        for snapshot in snapshots:
            code = str(snapshot.get("code") or "")
            generated_at = self._parse_datetime(snapshot.get("generated_at"))
            if not code or generated_at is None or snapshot.get("backtest_signal") != "long":
                continue

            signal_date = generated_at.date()
            signal_expiry_days = self._resolve_signal_expiry_days(snapshot, assumptions)
            completion_date = self._window_completion_date(
                signal_date=signal_date,
                signal_expiry_days=signal_expiry_days,
                horizon_days=horizon_days,
                assumptions=assumptions,
            )
            if completion_date > date.today():
                continue
            lookahead_days = self._required_lookahead_days(
                signal_expiry_days=signal_expiry_days,
                horizon_days=horizon_days,
                assumptions=assumptions,
            )
            end_date = signal_date + timedelta(days=max(lookahead_days, 20))
            existing = code_windows.get(code)
            if existing is None:
                code_windows[code] = (signal_date, end_date)
                continue
            code_windows[code] = (min(existing[0], signal_date), max(existing[1], end_date))

        cached_bars: Dict[str, List[DiscoveryBacktestBar]] = {}
        for code, (start_date, end_date) in code_windows.items():
            try:
                cached_bars[code] = self._fetch_bars_for_range(code, start_date, end_date)
            except Exception as exc:
                logger.warning("Discovery backtest prefetch failed for %s: %s", code, exc)
        return cached_bars

    def _fetch_bars_for_range(self, code: str, start_date: date, end_date: date) -> List[DiscoveryBacktestBar]:
        """Fetch and normalize one daily-bar window for a stock code."""
        df, _source = self.fetcher_manager.get_daily_data(
            code,
            start_date=start_date.strftime("%Y-%m-%d"),
            end_date=end_date.strftime("%Y-%m-%d"),
            days=max((end_date - start_date).days + 5, 20),
        )
        if df is None or df.empty:
            return []

        if "date" in df.columns:
            df = df.sort_values("date")
        bars: List[DiscoveryBacktestBar] = []
        for _, row in df.iterrows():
            bar_date = self._row_date(row.get("date"))
            if bar_date is None or bar_date < start_date:
                continue
            bars.append(
                DiscoveryBacktestBar(
                    date=bar_date,
                    open=self._float_or_none(row.get("open")),
                    high=self._float_or_none(row.get("high")),
                    low=self._float_or_none(row.get("low")),
                    close=self._float_or_none(row.get("close")),
                )
            )
        return bars

    def _load_forward_bars(
        self,
        code: str,
        signal_date: date,
        *,
        lookahead_days: int,
        prefetched_bars: Optional[Sequence[DiscoveryBacktestBar]] = None,
    ) -> List[DiscoveryBacktestBar]:
        """Load daily bars that cover the signal date and forward horizon."""
        end_date = signal_date + timedelta(days=max(lookahead_days, 20))
        if prefetched_bars is not None:
            return [bar for bar in prefetched_bars if signal_date <= bar.date <= end_date]
        return self._fetch_bars_for_range(code, signal_date, end_date)

    def _find_entry_fill(
        self,
        snapshot: Dict[str, Any],
        bars: Sequence[DiscoveryBacktestBar],
        *,
        assumptions: DiscoveryBacktestAssumptions,
        signal_expiry_days: int,
    ) -> DiscoveryEntryFill:
        """Find the first fill according to the stored rule and execution assumptions."""
        if not bars:
            return DiscoveryEntryFill(status="not_filled")

        entry_signal = str(snapshot.get("entry_signal") or "")
        entry_low = self._float_or_none(snapshot.get("entry_low"))
        entry_high = self._float_or_none(snapshot.get("entry_high"))
        trigger_price = self._float_or_none(snapshot.get("trigger_price"))
        planned_entry = self._float_or_none(snapshot.get("planned_entry_price"))
        if entry_low is None or entry_high is None:
            return DiscoveryEntryFill(status="not_filled", fill_reason="missing_entry_zone")

        start_index = max(0, assumptions.entry_delay_days)
        if start_index >= len(bars):
            return DiscoveryEntryFill(status="not_filled", fill_reason="entry_delay_out_of_range")

        max_search_days = max(1, signal_expiry_days)
        end_index = min(len(bars), start_index + max_search_days)
        limit_up_blocked = False

        for index in range(start_index, end_index):
            bar = bars[index]
            if bar.high is None or bar.low is None:
                continue

            qualifies = False
            modeled_entry_price: Optional[float] = None
            if entry_signal == "buy_breakout":
                if trigger_price is None or bar.high < trigger_price:
                    continue
                qualifies = True
                modeled_entry_price = self._resolve_breakout_entry_price(
                    bar=bar,
                    planned_entry=planned_entry,
                    trigger_price=trigger_price,
                    fallback_price=entry_high,
                )
            else:
                touched_zone = bar.low <= entry_high and bar.high >= entry_low
                if not touched_zone:
                    continue
                qualifies = True
                modeled_entry_price = self._resolve_zone_entry_price(
                    bar=bar,
                    planned_entry=planned_entry,
                    entry_low=entry_low,
                    entry_high=entry_high,
                )

            if not qualifies or modeled_entry_price is None:
                continue

            prev_close = self._previous_close(snapshot=snapshot, bars=bars, index=index)
            if self._is_limit_up_locked(bar, prev_close, code=str(snapshot.get("code") or ""), name=str(snapshot.get("name") or "")):
                limit_up_blocked = True
                continue

            if assumptions.fill_mode == "close":
                fill_price = self._rounded_or_none(bar.close) or modeled_entry_price
                return DiscoveryEntryFill(
                    status="filled",
                    fill_index=index,
                    qualifying_date=bar.date.isoformat(),
                    entry_date=bar.date.isoformat(),
                    entry_price=fill_price,
                    fill_reason="close_fill",
                )

            if assumptions.fill_mode == "next_open":
                next_index = index + 1
                if next_index >= len(bars) or bars[next_index].open is None:
                    continue
                next_bar = bars[next_index]
                next_prev_close = self._previous_close(snapshot=snapshot, bars=bars, index=next_index)
                if self._is_limit_up_locked(
                    next_bar,
                    next_prev_close,
                    code=str(snapshot.get("code") or ""),
                    name=str(snapshot.get("name") or ""),
                ):
                    limit_up_blocked = True
                    continue
                return DiscoveryEntryFill(
                    status="filled",
                    fill_index=next_index,
                    qualifying_date=bar.date.isoformat(),
                    entry_date=next_bar.date.isoformat(),
                    entry_price=self._rounded_or_none(next_bar.open),
                    fill_reason="next_open_fill",
                )

            return DiscoveryEntryFill(
                status="filled",
                fill_index=index,
                qualifying_date=bar.date.isoformat(),
                entry_date=bar.date.isoformat(),
                entry_price=modeled_entry_price,
                fill_reason="trigger_fill",
            )

        if limit_up_blocked:
            return DiscoveryEntryFill(status="entry_blocked_limit_up", fill_reason="limit_up_locked")
        searched_full_window = (end_index - start_index) >= max_search_days
        status = "expired_not_filled" if searched_full_window else "not_filled"
        return DiscoveryEntryFill(status=status, fill_reason="signal_not_triggered")

    @staticmethod
    def _resolve_breakout_entry_price(
        *,
        bar: DiscoveryBacktestBar,
        planned_entry: Optional[float],
        trigger_price: float,
        fallback_price: float,
    ) -> float:
        """Resolve a breakout fill price with gap-aware logic."""
        if bar.open is not None and bar.open >= trigger_price:
            return round(bar.open, 2)
        if (
            planned_entry is not None
            and bar.low is not None
            and bar.high is not None
            and bar.low <= planned_entry <= bar.high
        ):
            return round(planned_entry, 2)
        return round(trigger_price or fallback_price, 2)

    @staticmethod
    def _resolve_zone_entry_price(
        *,
        bar: DiscoveryBacktestBar,
        planned_entry: Optional[float],
        entry_low: float,
        entry_high: float,
    ) -> float:
        """Resolve a zone fill price with gap-aware logic."""
        if bar.open is not None and entry_low <= bar.open <= entry_high:
            return round(bar.open, 2)
        if (
            planned_entry is not None
            and bar.low is not None
            and bar.high is not None
            and bar.low <= planned_entry <= bar.high
        ):
            return round(planned_entry, 2)
        if bar.low is not None and bar.low <= entry_low:
            return round(entry_low, 2)
        return round(entry_high, 2)

    def _simulate_exit(
        self,
        *,
        snapshot: Dict[str, Any],
        entry_price: float,
        forward_bars: Sequence[DiscoveryBacktestBar],
        stop_loss: Optional[float],
        take_profit: Optional[float],
        time_stop_days: int,
        signal_invalidation_price: Optional[float],
        assumptions: DiscoveryBacktestAssumptions,
        horizon_days: int,
    ) -> Dict[str, Any]:
        """Simulate stop-loss/take-profit/window-end exit with limit-down handling."""
        if not forward_bars:
            return self._empty_exit("no_forward_bars")

        minimum_exit_index = assumptions.min_hold_days
        if len(forward_bars) <= minimum_exit_index:
            return self._empty_exit("holding_window_too_short")

        code = str(snapshot.get("code") or "")
        name = str(snapshot.get("name") or "")
        hit_stop_loss = False if stop_loss is not None else None
        hit_take_profit = False if take_profit is not None else None
        first_hit = "neither"
        first_hit_date: Optional[str] = None

        resolved_time_stop_days = max(1, int(time_stop_days or horizon_days or 1))
        resolved_horizon_days = max(1, int(horizon_days or 1))
        planned_end_index = min(len(forward_bars) - 1, max(minimum_exit_index, min(resolved_horizon_days, resolved_time_stop_days)))
        planned_exit_reason = "time_stop" if resolved_time_stop_days <= resolved_horizon_days else "window_end"
        pending_exit_kind: Optional[str] = None
        last_limit_down_date: Optional[str] = None

        def finalize_delayed_exit(exit_bar: DiscoveryBacktestBar, kind: str, holding_days: int) -> Dict[str, Any]:
            """Finalize a delayed exit after the market unlocks."""
            nonlocal first_hit, first_hit_date, hit_stop_loss, hit_take_profit

            exit_price: Optional[float]
            exit_reason: str
            final_first_hit = first_hit
            final_first_hit_date = first_hit_date or last_limit_down_date or exit_bar.date.isoformat()

            if kind == "stop_loss":
                exit_price, exit_reason = self._resolve_stop_exit_price(exit_bar, stop_loss)
                return self._finalize_exit(
                    entry_price=entry_price,
                    exit_bar=exit_bar,
                    exit_price=exit_price,
                    exit_reason="delayed_stop_loss_after_limit_down"
                    if exit_reason == "stop_loss"
                    else "delayed_gap_stop_loss_after_limit_down",
                    hit_stop_loss=True,
                    hit_take_profit=hit_take_profit,
                    first_hit=final_first_hit,
                    first_hit_date=final_first_hit_date,
                    holding_days=holding_days,
                    assumptions=assumptions,
                )

            exit_price = self._rounded_or_none(exit_bar.close)
            if exit_price is None:
                exit_price = self._rounded_or_none(exit_bar.open)

            if kind == "signal_invalidation":
                if final_first_hit == "neither":
                    final_first_hit = "signal_invalidation"
                return self._finalize_exit(
                    entry_price=entry_price,
                    exit_bar=exit_bar,
                    exit_price=exit_price,
                    exit_reason="delayed_signal_invalidation_after_limit_down",
                    hit_stop_loss=hit_stop_loss,
                    hit_take_profit=hit_take_profit,
                    first_hit=final_first_hit,
                    first_hit_date=final_first_hit_date,
                    holding_days=holding_days,
                    assumptions=assumptions,
                )

            if kind == "time_stop":
                if final_first_hit == "neither":
                    final_first_hit = "time_stop"
                return self._finalize_exit(
                    entry_price=entry_price,
                    exit_bar=exit_bar,
                    exit_price=exit_price,
                    exit_reason="delayed_time_stop_after_limit_down",
                    hit_stop_loss=hit_stop_loss,
                    hit_take_profit=hit_take_profit,
                    first_hit=final_first_hit,
                    first_hit_date=final_first_hit_date,
                    holding_days=holding_days,
                    assumptions=assumptions,
                )

            if final_first_hit == "neither":
                final_first_hit = "window_end"
            return self._finalize_exit(
                entry_price=entry_price,
                exit_bar=exit_bar,
                exit_price=exit_price,
                exit_reason="delayed_window_end_after_limit_down",
                hit_stop_loss=hit_stop_loss,
                hit_take_profit=hit_take_profit,
                first_hit=final_first_hit,
                first_hit_date=final_first_hit_date,
                holding_days=holding_days,
                assumptions=assumptions,
            )

        for index in range(minimum_exit_index, planned_end_index + 1):
            bar = forward_bars[index]
            prev_close = self._previous_close_from_forward_bars(forward_bars, index, entry_price=entry_price)
            down_locked = self._is_limit_down_locked(bar, prev_close, code=code, name=name)

            if pending_exit_kind is not None:
                if down_locked:
                    last_limit_down_date = bar.date.isoformat()
                    continue
                return finalize_delayed_exit(bar, pending_exit_kind, index)

            stop_hit = stop_loss is not None and bar.low is not None and bar.low <= stop_loss
            target_hit = take_profit is not None and bar.high is not None and bar.high >= take_profit
            signal_invalidated = (
                signal_invalidation_price is not None
                and bar.close is not None
                and bar.close <= signal_invalidation_price
            )
            if stop_hit:
                hit_stop_loss = True
            if target_hit:
                hit_take_profit = True
            if not stop_hit and not target_hit and not signal_invalidated:
                continue

            if first_hit == "neither":
                first_hit_date = bar.date.isoformat()

            if stop_hit and target_hit:
                if down_locked:
                    pending_exit_kind = "stop_loss"
                    first_hit = "ambiguous"
                    if first_hit_date is None:
                        first_hit_date = bar.date.isoformat()
                    last_limit_down_date = bar.date.isoformat()
                    continue
                exit_price, exit_reason, first_hit = self._resolve_ambiguous_exit(bar, stop_loss, take_profit)
                return self._finalize_exit(
                    entry_price=entry_price,
                    exit_bar=bar,
                    exit_price=exit_price,
                    exit_reason=exit_reason,
                    hit_stop_loss=hit_stop_loss,
                    hit_take_profit=hit_take_profit,
                    first_hit=first_hit,
                    first_hit_date=first_hit_date,
                    holding_days=index,
                    assumptions=assumptions,
                )

            if stop_hit:
                if down_locked:
                    pending_exit_kind = "stop_loss"
                    first_hit = "stop_loss"
                    if first_hit_date is None:
                        first_hit_date = bar.date.isoformat()
                    last_limit_down_date = bar.date.isoformat()
                    continue
                exit_price, exit_reason = self._resolve_stop_exit_price(bar, stop_loss)
                return self._finalize_exit(
                    entry_price=entry_price,
                    exit_bar=bar,
                    exit_price=exit_price,
                    exit_reason=exit_reason,
                    hit_stop_loss=hit_stop_loss,
                    hit_take_profit=hit_take_profit,
                    first_hit="stop_loss",
                    first_hit_date=first_hit_date,
                    holding_days=index,
                    assumptions=assumptions,
                )

            if target_hit:
                exit_price, exit_reason = self._resolve_take_profit_exit_price(bar, take_profit)
                return self._finalize_exit(
                    entry_price=entry_price,
                    exit_bar=bar,
                    exit_price=exit_price,
                    exit_reason=exit_reason,
                    hit_stop_loss=hit_stop_loss,
                    hit_take_profit=hit_take_profit,
                    first_hit="take_profit",
                    first_hit_date=first_hit_date,
                    holding_days=index,
                    assumptions=assumptions,
                )

            if signal_invalidated:
                if down_locked:
                    pending_exit_kind = "signal_invalidation"
                    if first_hit == "neither":
                        first_hit = "signal_invalidation"
                        first_hit_date = bar.date.isoformat()
                    last_limit_down_date = bar.date.isoformat()
                    continue
                return self._finalize_exit(
                    entry_price=entry_price,
                    exit_bar=bar,
                    exit_price=self._rounded_or_none(bar.close),
                    exit_reason="signal_invalidation_close",
                    hit_stop_loss=hit_stop_loss,
                    hit_take_profit=hit_take_profit,
                    first_hit="signal_invalidation" if first_hit == "neither" else first_hit,
                    first_hit_date=first_hit_date or bar.date.isoformat(),
                    holding_days=index,
                    assumptions=assumptions,
                )

        for index in range(planned_end_index + 1, len(forward_bars)):
            bar = forward_bars[index]
            prev_close = self._previous_close_from_forward_bars(forward_bars, index, entry_price=entry_price)
            down_locked = self._is_limit_down_locked(bar, prev_close, code=code, name=name)
            if pending_exit_kind is not None:
                if down_locked:
                    last_limit_down_date = bar.date.isoformat()
                    continue
                return finalize_delayed_exit(bar, pending_exit_kind, index)

        planned_exit_bar = forward_bars[planned_end_index]
        planned_prev_close = self._previous_close_from_forward_bars(
            forward_bars,
            planned_end_index,
            entry_price=entry_price,
        )
        if self._is_limit_down_locked(planned_exit_bar, planned_prev_close, code=code, name=name):
            exit_kind = pending_exit_kind or planned_exit_reason
            last_limit_down_date = planned_exit_bar.date.isoformat()
            if pending_exit_kind is None:
                for index in range(planned_end_index + 1, len(forward_bars)):
                    bar = forward_bars[index]
                    prev_close = self._previous_close_from_forward_bars(forward_bars, index, entry_price=entry_price)
                    if self._is_limit_down_locked(bar, prev_close, code=code, name=name):
                        last_limit_down_date = bar.date.isoformat()
                        continue
                    return finalize_delayed_exit(bar, exit_kind, index)
            payload = self._empty_exit("exit_blocked_limit_down")
            payload.update(
                {
                    "first_hit": first_hit if first_hit != "neither" else exit_kind,
                    "first_hit_date": first_hit_date or last_limit_down_date,
                    "hit_stop_loss": hit_stop_loss,
                    "hit_take_profit": hit_take_profit,
                    "holding_days": None,
                }
            )
            return payload

        exit_price = self._rounded_or_none(planned_exit_bar.close)
        if exit_price is None:
            exit_price = self._rounded_or_none(planned_exit_bar.open)
        if first_hit == "neither":
            first_hit = planned_exit_reason
            first_hit_date = first_hit_date or planned_exit_bar.date.isoformat()
        return self._finalize_exit(
            entry_price=entry_price,
            exit_bar=planned_exit_bar,
            exit_price=exit_price,
            exit_reason=planned_exit_reason,
            hit_stop_loss=hit_stop_loss,
            hit_take_profit=hit_take_profit,
            first_hit=first_hit,
            first_hit_date=first_hit_date,
            holding_days=planned_end_index,
            assumptions=assumptions,
        )

    def _apply_portfolio_constraints(
        self,
        results: Sequence[Dict[str, Any]],
        *,
        assumptions: DiscoveryBacktestAssumptions,
    ) -> Dict[str, Any]:
        """Apply portfolio-level caps across completed single-signal executions."""
        tradable_rows = [row for row in results if row.get("status") == "completed"]
        tradable_rows.sort(
            key=lambda row: (
                str(row.get("entry_date") or ""),
                -float(row.get("score") or 0.0),
                str(row.get("generated_at") or ""),
            )
        )

        open_positions: List[PortfolioOpenTrade] = []
        entry_day_counts: Dict[str, int] = {}
        accepted_rows: List[Dict[str, Any]] = []
        realized_contributions: List[float] = []
        portfolio_status_counts: Dict[str, int] = {"accepted": 0}
        total_requested_position_pct = 0
        total_allocated_position_pct = 0
        loss_streak = 0
        reduction_activations = 0

        for row in tradable_rows:
            entry_date = self._row_date(row.get("entry_date"))
            if entry_date is None:
                row["portfolio_skip_reason"] = "invalid_entry_date"
                portfolio_status_counts["invalid_entry_date"] = portfolio_status_counts.get("invalid_entry_date", 0) + 1
                continue

            open_positions, loss_streak, released = self._release_closed_positions(
                open_positions,
                as_of_entry_date=entry_date,
                current_loss_streak=loss_streak,
            )
            if released:
                realized_contributions.extend(released)

            requested_pct = max(0, int(row.get("requested_position_pct") or 0))
            total_requested_position_pct += requested_pct
            if requested_pct <= 0:
                row["portfolio_skip_reason"] = "zero_requested_position"
                portfolio_status_counts["zero_requested_position"] = (
                    portfolio_status_counts.get("zero_requested_position", 0) + 1
                )
                continue

            row_is_weak_market = self._is_weak_market_row(row)
            row["weak_market_applied"] = row_is_weak_market
            row["weak_market_action"] = str(row.get("weak_market_action") or "normal")
            weak_market_position_pct = row.get("weak_market_position_pct")
            if weak_market_position_pct in (None, ""):
                weak_market_position_pct = requested_pct
            try:
                row["weak_market_position_pct"] = max(0, int(weak_market_position_pct))
            except (TypeError, ValueError):
                row["weak_market_position_pct"] = requested_pct
            if row_is_weak_market and assumptions.weak_market_skip_entries:
                row["portfolio_skip_reason"] = "weak_market_skip_entries"
                portfolio_status_counts["weak_market_skip_entries"] = (
                    portfolio_status_counts.get("weak_market_skip_entries", 0) + 1
                )
                continue

            if assumptions.max_new_positions_per_day > 0 and entry_day_counts.get(entry_date.isoformat(), 0) >= assumptions.max_new_positions_per_day:
                row["portfolio_skip_reason"] = "max_new_positions_per_day"
                portfolio_status_counts["max_new_positions_per_day"] = (
                    portfolio_status_counts.get("max_new_positions_per_day", 0) + 1
                )
                continue

            if any(position.code == str(row.get("code") or "") for position in open_positions):
                row["portfolio_skip_reason"] = "same_stock_already_open"
                portfolio_status_counts["same_stock_already_open"] = (
                    portfolio_status_counts.get("same_stock_already_open", 0) + 1
                )
                continue

            if assumptions.max_concurrent_positions > 0 and len(open_positions) >= assumptions.max_concurrent_positions:
                row["portfolio_skip_reason"] = "max_concurrent_positions"
                portfolio_status_counts["max_concurrent_positions"] = (
                    portfolio_status_counts.get("max_concurrent_positions", 0) + 1
                )
                continue

            allowed_position_pct = requested_pct
            if assumptions.max_position_pct > 0:
                allowed_position_pct = min(allowed_position_pct, assumptions.max_position_pct)

            if row_is_weak_market:
                if row["weak_market_position_pct"] > 0:
                    allowed_position_pct = min(allowed_position_pct, row["weak_market_position_pct"])
                if assumptions.weak_market_max_position_pct > 0:
                    allowed_position_pct = min(allowed_position_pct, assumptions.weak_market_max_position_pct)
                if assumptions.weak_market_max_total_exposure_pct > 0:
                    weak_market_exposure = sum(
                        position.allocated_position_pct for position in open_positions if position.is_weak_market
                    )
                    allowed_position_pct = min(
                        allowed_position_pct,
                        max(0, assumptions.weak_market_max_total_exposure_pct - weak_market_exposure),
                    )
                    if allowed_position_pct <= 0:
                        row["portfolio_skip_reason"] = "weak_market_max_total_exposure_pct"
                        portfolio_status_counts["weak_market_max_total_exposure_pct"] = (
                            portfolio_status_counts.get("weak_market_max_total_exposure_pct", 0) + 1
                        )
                        continue

            reduced_for_losses = False
            if (
                assumptions.reduce_after_losses > 0
                and loss_streak >= assumptions.reduce_after_losses
                and assumptions.reduced_position_pct > 0
            ):
                allowed_position_pct = min(allowed_position_pct, assumptions.reduced_position_pct)
                reduced_for_losses = True
                reduction_activations += 1

            active_exposure = sum(position.allocated_position_pct for position in open_positions)
            remaining_total_exposure = max(0, 100 - active_exposure)
            if remaining_total_exposure <= 0:
                row["portfolio_skip_reason"] = "no_portfolio_capacity"
                portfolio_status_counts["no_portfolio_capacity"] = (
                    portfolio_status_counts.get("no_portfolio_capacity", 0) + 1
                )
                continue

            primary_sector = self._primary_sector(row)
            sector_capacity = allowed_position_pct
            if assumptions.max_industry_position_pct > 0 and primary_sector != "unknown":
                used_sector_exposure = sum(
                    position.allocated_position_pct
                    for position in open_positions
                    if position.primary_sector == primary_sector
                )
                sector_capacity = min(
                    sector_capacity,
                    max(0, assumptions.max_industry_position_pct - used_sector_exposure),
                )

            allocated_position_pct = min(allowed_position_pct, remaining_total_exposure, sector_capacity)
            if allocated_position_pct <= 0:
                skip_reason = "max_industry_position_pct" if primary_sector != "unknown" else "no_portfolio_capacity"
                row["portfolio_skip_reason"] = skip_reason
                portfolio_status_counts[skip_reason] = portfolio_status_counts.get(skip_reason, 0) + 1
                continue

            simulated_return_pct = self._float_or_none(row.get("simulated_return_pct")) or 0.0
            contribution = round(simulated_return_pct * allocated_position_pct / 100, 2)
            row["portfolio_included"] = True
            row["portfolio_skip_reason"] = None
            row["allocated_position_pct"] = int(allocated_position_pct)
            row["portfolio_return_contribution_pct"] = contribution
            row["primary_sector"] = primary_sector
            row["position_reduced_after_losses"] = reduced_for_losses
            row["portfolio_requested_position_pct"] = requested_pct
            total_allocated_position_pct += int(allocated_position_pct)
            entry_day_counts[entry_date.isoformat()] = entry_day_counts.get(entry_date.isoformat(), 0) + 1
            portfolio_status_counts["accepted"] += 1
            accepted_rows.append(row)

            open_positions.append(
                PortfolioOpenTrade(
                    code=str(row.get("code") or ""),
                    primary_sector=primary_sector,
                    allocated_position_pct=int(allocated_position_pct),
                    exit_date=self._row_date(row.get("exit_date")),
                    portfolio_return_contribution_pct=contribution,
                    is_weak_market=row_is_weak_market,
                )
            )

        if open_positions:
            _, _, released = self._release_closed_positions(
                open_positions,
                as_of_entry_date=date.max,
                current_loss_streak=loss_streak,
            )
            realized_contributions.extend(released)

        realized_return_pct = round(sum(realized_contributions), 2) if realized_contributions else 0.0
        max_drawdown_pct = self._max_drawdown_pct(realized_contributions) or 0.0
        accepted_rate = round(len(accepted_rows) / len(tradable_rows) * 100, 2) if tradable_rows else None
        return {
            "accepted_signals": len(accepted_rows),
            "rejected_signals": max(0, len(tradable_rows) - len(accepted_rows)),
            "accepted_rate": accepted_rate,
            "total_requested_position_pct": total_requested_position_pct,
            "total_allocated_position_pct": total_allocated_position_pct,
            "avg_allocated_position_pct": round(
                total_allocated_position_pct / len(accepted_rows), 2
            )
            if accepted_rows
            else None,
            "realized_return_pct": realized_return_pct,
            "max_drawdown_pct": max_drawdown_pct,
            "loss_streak_reduction_activations": reduction_activations,
            "status_counts": portfolio_status_counts,
        }

    def _release_closed_positions(
        self,
        open_positions: Sequence[PortfolioOpenTrade],
        *,
        as_of_entry_date: date,
        current_loss_streak: int,
    ) -> Tuple[List[PortfolioOpenTrade], int, List[float]]:
        """Release positions that closed before the next entry date."""
        remaining: List[PortfolioOpenTrade] = []
        released_returns: List[float] = []
        loss_streak = max(0, int(current_loss_streak or 0))

        sorted_positions = sorted(
            open_positions,
            key=lambda position: (
                position.exit_date or date.max,
                position.code,
            ),
        )
        for position in sorted_positions:
            if position.exit_date is None or position.exit_date >= as_of_entry_date:
                remaining.append(position)
                continue
            released_returns.append(position.portfolio_return_contribution_pct)
            if position.portfolio_return_contribution_pct < 0:
                loss_streak += 1
            else:
                loss_streak = 0
        return remaining, loss_streak, released_returns

    @staticmethod
    def _finalize_exit(
        *,
        entry_price: float,
        exit_bar: DiscoveryBacktestBar,
        exit_price: Optional[float],
        exit_reason: str,
        hit_stop_loss: Optional[bool],
        hit_take_profit: Optional[bool],
        first_hit: str,
        first_hit_date: Optional[str],
        holding_days: int,
        assumptions: DiscoveryBacktestAssumptions,
    ) -> Dict[str, Any]:
        """Finalize one completed exit payload."""
        gross_return_pct, simulated_return_pct, cost_drag_pct = DiscoveryBacktestService._compute_returns(
            entry_price=entry_price,
            exit_price=exit_price,
            assumptions=assumptions,
        )
        return {
            "status": "completed",
            "exit_date": exit_bar.date.isoformat(),
            "exit_price": round(exit_price, 2) if exit_price is not None else None,
            "exit_reason": exit_reason,
            "gross_return_pct": gross_return_pct,
            "simulated_return_pct": simulated_return_pct,
            "cost_drag_pct": cost_drag_pct,
            "hit_stop_loss": hit_stop_loss,
            "hit_take_profit": hit_take_profit,
            "first_hit": first_hit,
            "first_hit_date": first_hit_date,
            "holding_days": holding_days,
        }

    @staticmethod
    def _empty_exit(status: str) -> Dict[str, Any]:
        """Return a stable non-completed exit payload."""
        return {
            "status": status,
            "exit_date": None,
            "exit_price": None,
            "exit_reason": status,
            "gross_return_pct": None,
            "simulated_return_pct": None,
            "cost_drag_pct": None,
            "hit_stop_loss": None,
            "hit_take_profit": None,
            "first_hit": "not_applicable",
            "first_hit_date": None,
            "holding_days": None,
        }

    @staticmethod
    def _resolve_stop_exit_price(bar: DiscoveryBacktestBar, stop_loss: Optional[float]) -> Tuple[Optional[float], str]:
        """Resolve stop-loss execution price with gap handling."""
        if stop_loss is None:
            return None, "stop_loss"
        if bar.open is not None and bar.open <= stop_loss:
            return round(bar.open, 2), "gap_stop_loss"
        return round(stop_loss, 2), "stop_loss"

    @staticmethod
    def _resolve_take_profit_exit_price(
        bar: DiscoveryBacktestBar,
        take_profit: Optional[float],
    ) -> Tuple[Optional[float], str]:
        """Resolve take-profit execution price with gap handling."""
        if take_profit is None:
            return None, "take_profit"
        if bar.open is not None and bar.open >= take_profit:
            return round(bar.open, 2), "gap_take_profit"
        return round(take_profit, 2), "take_profit"

    def _resolve_ambiguous_exit(
        self,
        bar: DiscoveryBacktestBar,
        stop_loss: Optional[float],
        take_profit: Optional[float],
    ) -> Tuple[Optional[float], str, str]:
        """Resolve a bar that touches both stop-loss and take-profit."""
        if bar.open is not None and stop_loss is not None and bar.open <= stop_loss:
            return round(bar.open, 2), "gap_stop_loss", "stop_loss"
        if bar.open is not None and take_profit is not None and bar.open >= take_profit:
            return round(bar.open, 2), "gap_take_profit", "take_profit"
        if stop_loss is not None:
            return round(stop_loss, 2), "ambiguous_stop_loss", "ambiguous"
        if take_profit is not None:
            return round(take_profit, 2), "ambiguous_take_profit", "ambiguous"
        return bar.close, "ambiguous_window_end", "ambiguous"

    @staticmethod
    def _compute_returns(
        *,
        entry_price: Optional[float],
        exit_price: Optional[float],
        assumptions: DiscoveryBacktestAssumptions,
    ) -> Tuple[Optional[float], Optional[float], Optional[float]]:
        """Compute gross return, net return, and transaction cost drag."""
        if entry_price is None or exit_price is None or entry_price <= 0:
            return None, None, None

        gross_return_pct = round((exit_price - entry_price) / entry_price * 100, 2)
        entry_cost_rate = (assumptions.slippage_bps + assumptions.commission_bps) / 10000
        exit_cost_rate = (assumptions.slippage_bps + assumptions.commission_bps + assumptions.stamp_tax_bps) / 10000
        net_entry = entry_price * (1 + entry_cost_rate)
        net_exit = exit_price * (1 - exit_cost_rate)
        simulated_return_pct = round((net_exit - net_entry) / net_entry * 100, 2)
        cost_drag_pct = round(gross_return_pct - simulated_return_pct, 2)
        return gross_return_pct, simulated_return_pct, cost_drag_pct

    def _dedupe_snapshots(
        self,
        snapshots: Sequence[Dict[str, Any]],
        *,
        assumptions: DiscoveryBacktestAssumptions,
    ) -> List[Dict[str, Any]]:
        """Keep one strongest signal per stock per day for research realism."""
        if not assumptions.dedupe_same_day:
            return list(snapshots)

        best_by_key: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for row in snapshots:
            generated_date = str(row.get("generated_at") or "")[:10]
            code = str(row.get("code") or "")
            if not generated_date or not code:
                continue
            group_key = (generated_date, code)
            current = best_by_key.get(group_key)
            if current is None or self._dedupe_rank(row) > self._dedupe_rank(current):
                best_by_key[group_key] = row

        results = list(best_by_key.values())
        results.sort(key=self._snapshot_sort_key, reverse=True)
        return results

    @staticmethod
    def _dedupe_rank(snapshot: Dict[str, Any]) -> Tuple[int, int, float, float, str]:
        """Rank candidate snapshots for same-day de-duplication."""
        decision = str(snapshot.get("decision_signal") or "")
        if decision == "buy":
            decision_priority = 3
        elif decision == "avoid":
            decision_priority = 1
        else:
            decision_priority = 2
        return (
            decision_priority,
            1 if snapshot.get("is_actionable") else 0,
            float(snapshot.get("score") or 0.0),
            float(snapshot.get("raw_score") or 0.0),
            str(snapshot.get("generated_at") or ""),
        )

    @staticmethod
    def _snapshot_sort_key(snapshot: Dict[str, Any]) -> Tuple[str, str]:
        """Sort snapshots from newest to oldest."""
        return (str(snapshot.get("generated_at") or ""), str(snapshot.get("signal_key") or ""))

    @staticmethod
    def _resolve_signal_expiry_days(
        snapshot: Dict[str, Any],
        assumptions: DiscoveryBacktestAssumptions,
    ) -> int:
        """Resolve how many trading days a signal stays valid for entry."""
        if assumptions.signal_expiry_days > 0:
            return assumptions.signal_expiry_days
        return max(1, int(snapshot.get("valid_for_days") or 1))

    @staticmethod
    def _snapshot_trade_plan(snapshot: Dict[str, Any]) -> Dict[str, Any]:
        """Return the stored trade-plan payload if one exists."""
        trade_plan = snapshot.get("trade_plan")
        if isinstance(trade_plan, dict):
            return dict(trade_plan)

        features = snapshot.get("features")
        if isinstance(features, dict):
            nested_trade_plan = features.get("trade_plan")
            if isinstance(nested_trade_plan, dict):
                return dict(nested_trade_plan)
        return {}

    @classmethod
    def _trade_plan_value(cls, snapshot: Dict[str, Any], key: str, default: Any = None) -> Any:
        """Read a trade-plan value from top-level fields or nested features."""
        value = snapshot.get(key)
        if value not in (None, ""):
            return value
        trade_plan = cls._snapshot_trade_plan(snapshot)
        value = trade_plan.get(key)
        if value not in (None, ""):
            return value
        return default

    @classmethod
    def _trade_plan_int(cls, snapshot: Dict[str, Any], key: str, default: int = 0) -> int:
        """Return a positive integer trade-plan value."""
        value = cls._trade_plan_value(snapshot, key, default)
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return max(0, int(default))

    @classmethod
    def _trade_plan_float(cls, snapshot: Dict[str, Any], key: str, default: Optional[float] = None) -> Optional[float]:
        """Return a float trade-plan value."""
        value = cls._trade_plan_value(snapshot, key, default)
        return cls._float_or_none(value)

    @classmethod
    def _trade_plan_str(cls, snapshot: Dict[str, Any], key: str, default: str = "") -> str:
        """Return a normalized string trade-plan value."""
        value = cls._trade_plan_value(snapshot, key, default)
        return str(value or default)

    def _snapshot_payload_context(self, snapshot: Dict[str, Any], *, horizon_days: int) -> Dict[str, Any]:
        """Build a replay-safe snapshot context for evaluation and portfolio rules."""
        features = dict(snapshot.get("features") or {})
        market_filter = dict(snapshot.get("market_filter") or features.get("market_filter") or {})
        technical_context = dict(snapshot.get("technical_context") or features.get("technical_context") or {})
        quote = dict(snapshot.get("quote") or features.get("quote") or {})
        trade_plan = self._snapshot_trade_plan(snapshot)

        requested_position_pct = max(0, int(snapshot.get("position_pct") or 0))
        valid_for_days = max(1, self._trade_plan_int(snapshot, "valid_for_days", horizon_days or 1))
        time_stop_days = max(1, self._trade_plan_int(snapshot, "time_stop_days", valid_for_days))
        entry_signal = str(snapshot.get("entry_signal") or "")
        entry_low = self._float_or_none(snapshot.get("entry_low"))
        entry_high = self._float_or_none(snapshot.get("entry_high"))
        trigger_price = self._float_or_none(snapshot.get("trigger_price"))

        signal_invalidation_price = self._trade_plan_float(snapshot, "signal_invalidation_price")
        if signal_invalidation_price is None:
            if entry_signal == "buy_breakout":
                signal_invalidation_price = trigger_price or entry_high or entry_low
            else:
                signal_invalidation_price = entry_low or trigger_price or entry_high

        add_on_trigger_price = self._trade_plan_float(snapshot, "add_on_trigger_price")
        if add_on_trigger_price is None and trade_plan:
            add_on_trigger_price = self._float_or_none(trade_plan.get("add_on_trigger_price"))

        signal_invalidation_rule = self._trade_plan_value(snapshot, "signal_invalidation_rule")
        if signal_invalidation_rule in (None, ""):
            signal_invalidation_rule = "close_below_trigger" if entry_signal == "buy_breakout" else "close_below_entry_low"

        return {
            "features": features,
            "trade_plan": trade_plan,
            "quote": quote,
            "technical_context": technical_context,
            "market_filter": market_filter,
            "mapping_confidence": self._float_or_none(snapshot.get("mapping_confidence")),
            "mapping_counts": dict(snapshot.get("mapping_counts") or {}),
            "signal_invalidation_rule": signal_invalidation_rule,
            "signal_invalidation_price": self._rounded_or_none(signal_invalidation_price),
            "time_stop_days": time_stop_days,
            "weak_market_action": self._trade_plan_str(snapshot, "weak_market_action", "normal"),
            "weak_market_position_pct": max(
                0,
                self._trade_plan_int(snapshot, "weak_market_position_pct", requested_position_pct or 0),
            ),
            "add_on_rule": self._trade_plan_value(snapshot, "add_on_rule"),
            "add_on_trigger_price": self._rounded_or_none(add_on_trigger_price),
            "add_on_position_pct": self._trade_plan_int(snapshot, "add_on_position_pct", 0),
            "exit_rule_id": self._trade_plan_str(snapshot, "exit_rule_id", ""),
        }

    @staticmethod
    def _is_weak_market_row(row: Dict[str, Any]) -> bool:
        """Return whether one row should be treated as weak-market exposure."""
        weak_market_action = str(row.get("weak_market_action") or "").strip().lower()
        if weak_market_action and weak_market_action != "normal":
            return True

        market_filter = dict(row.get("market_filter") or {})
        market_score = DiscoveryBacktestService._float_or_none(market_filter.get("market_score"))
        market_trend = str(market_filter.get("market_trend") or "").strip().lower()
        if market_score is not None and market_score < 45.0:
            return True
        return "bear" in market_trend

    @staticmethod
    def _summarize_by_rule(results: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Compute grouped metrics by rule_id."""
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for item in results:
            rule_id = str(item.get("rule_id") or "unknown")
            grouped.setdefault(rule_id, []).append(item)

        summaries: List[Dict[str, Any]] = []
        for rule_id, rows in grouped.items():
            completed_rows = [row for row in rows if row.get("status") == "completed"]
            accepted_rows = [row for row in completed_rows if row.get("portfolio_included")]
            returns = [
                item.get("simulated_return_pct")
                for item in completed_rows
                if item.get("simulated_return_pct") is not None
            ]
            wins = [value for value in returns if value > 0]
            cost_drags = [
                item.get("cost_drag_pct")
                for item in completed_rows
                if item.get("cost_drag_pct") is not None
            ]
            holding_days = [
                item.get("holding_days")
                for item in completed_rows
                if item.get("holding_days") is not None
            ]
            contributions = [
                item.get("portfolio_return_contribution_pct")
                for item in accepted_rows
                if item.get("portfolio_return_contribution_pct") is not None
            ]
            summaries.append(
                {
                    "rule_id": rule_id,
                    "signals": len(rows),
                    "filled_signals": len(completed_rows),
                    "accepted_signals": len(accepted_rows),
                    "filled_rate": round(len(completed_rows) / len(rows) * 100, 2) if rows else None,
                    "accepted_rate": round(len(accepted_rows) / len(rows) * 100, 2) if rows else None,
                    "win_rate": round(len(wins) / len(returns) * 100, 2) if returns else None,
                    "avg_return_pct": round(sum(returns) / len(returns), 2) if returns else None,
                    "avg_portfolio_contribution_pct": round(sum(contributions) / len(contributions), 2)
                    if contributions
                    else None,
                    "avg_cost_drag_pct": round(sum(cost_drags) / len(cost_drags), 2) if cost_drags else None,
                    "avg_holding_days": round(sum(holding_days) / len(holding_days), 2) if holding_days else None,
                    "max_drawdown_pct": DiscoveryBacktestService._max_drawdown_pct(returns),
                    "take_profit_hit_rate": DiscoveryBacktestService._hit_rate(completed_rows, "hit_take_profit"),
                    "stop_loss_hit_rate": DiscoveryBacktestService._hit_rate(completed_rows, "hit_stop_loss"),
                }
            )
        summaries.sort(key=lambda item: (item["signals"], item.get("avg_return_pct") or 0.0), reverse=True)
        return summaries

    @staticmethod
    def _hit_rate(rows: Sequence[Dict[str, Any]], key: str) -> Optional[float]:
        """Return hit rate for boolean row fields."""
        values = [row.get(key) for row in rows if row.get(key) is not None]
        if not values:
            return None
        return round(sum(1 for value in values if value) / len(values) * 100, 2)

    @staticmethod
    def _max_drawdown_pct(returns: Sequence[float]) -> Optional[float]:
        """Compute max drawdown from sequential return contributions."""
        if not returns:
            return None
        equity = 1.0
        peak = 1.0
        max_drawdown = 0.0
        for value in returns:
            equity *= 1 + value / 100
            peak = max(peak, equity)
            if peak > 0:
                max_drawdown = min(max_drawdown, (equity - peak) / peak * 100)
        return round(max_drawdown, 2)

    @staticmethod
    def _status_counts(results: Sequence[Dict[str, Any]]) -> Dict[str, int]:
        """Count result statuses for quick auditability."""
        grouped: Dict[str, int] = {}
        for item in results:
            status = str(item.get("status") or "unknown")
            grouped[status] = grouped.get(status, 0) + 1
        return grouped

    @staticmethod
    def _base_result(snapshot: Dict[str, Any], *, status: str, **extra: Any) -> Dict[str, Any]:
        """Return stable result fields for one snapshot."""
        return {
            "status": status,
            "generated_at": snapshot.get("generated_at"),
            "signal_key": snapshot.get("signal_key"),
            "signal_version": snapshot.get("signal_version"),
            "code": snapshot.get("code"),
            "name": snapshot.get("name"),
            "rule_id": snapshot.get("rule_id"),
            "entry_signal": snapshot.get("entry_signal"),
            "decision_signal": snapshot.get("decision_signal"),
            "score": snapshot.get("score"),
            "mapping_source": snapshot.get("mapping_source"),
            "event_types": list(snapshot.get("event_types") or []),
            "sectors": list(snapshot.get("sectors") or []),
            "requested_position_pct": int(snapshot.get("position_pct") or 0),
            "risk_reward": snapshot.get("risk_reward"),
            "valid_for_days": snapshot.get("valid_for_days"),
            **extra,
        }

    @staticmethod
    def _apply_portfolio_defaults(result: Dict[str, Any]) -> None:
        """Attach stable portfolio fields before the overlay runs."""
        result.setdefault("portfolio_included", False)
        result.setdefault("portfolio_skip_reason", None)
        result.setdefault("allocated_position_pct", 0)
        result.setdefault("portfolio_return_contribution_pct", 0.0)
        result.setdefault("portfolio_requested_position_pct", int(result.get("requested_position_pct") or 0))
        result.setdefault("primary_sector", "unknown")
        result.setdefault("position_reduced_after_losses", False)

    @staticmethod
    def _row_date(value: Any) -> Optional[date]:
        """Parse pandas/python date values."""
        if value is None:
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        try:
            return datetime.fromisoformat(str(value)[:10]).date()
        except ValueError:
            return None

    @staticmethod
    def _parse_datetime(value: Any) -> Optional[datetime]:
        """Parse an ISO timestamp."""
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value))
        except ValueError:
            return None

    @staticmethod
    def _float_or_none(value: Any) -> Optional[float]:
        """Return a float or None."""
        if value is None:
            return None
        try:
            result = float(value)
        except (TypeError, ValueError):
            return None
        return result

    @staticmethod
    def _rounded_or_none(value: Optional[float]) -> Optional[float]:
        """Round a float to two decimals when present."""
        if value is None:
            return None
        return round(value, 2)

    @staticmethod
    def _primary_sector(row: Dict[str, Any]) -> str:
        """Return the first sector-like label for portfolio caps."""
        sectors = list(row.get("sectors") or [])
        if sectors:
            return str(sectors[0])
        mapping_source = str(row.get("mapping_source") or "")
        return mapping_source if mapping_source in {"industry", "concept"} else "unknown"

    def _previous_close(
        self,
        *,
        snapshot: Dict[str, Any],
        bars: Sequence[DiscoveryBacktestBar],
        index: int,
    ) -> Optional[float]:
        """Resolve previous close for one daily bar inside the forward window."""
        if index > 0 and bars[index - 1].close is not None:
            return bars[index - 1].close
        quote = dict(snapshot.get("quote") or {})
        candidates = [
            quote.get("pre_close"),
            quote.get("price"),
            snapshot.get("current_price"),
            snapshot.get("planned_entry_price"),
            snapshot.get("entry_low"),
        ]
        for candidate in candidates:
            value = self._float_or_none(candidate)
            if value is not None and value > 0:
                return value
        return None

    def _previous_close_from_forward_bars(
        self,
        bars: Sequence[DiscoveryBacktestBar],
        index: int,
        *,
        entry_price: float,
    ) -> Optional[float]:
        """Resolve previous close when simulating forward exits."""
        if index > 0 and bars[index - 1].close is not None:
            return bars[index - 1].close
        return entry_price if entry_price > 0 else None

    @staticmethod
    def _daily_limit_pct(*, code: str, name: str) -> float:
        """Return a rough A-share daily limit percentage."""
        name_upper = str(name or "").upper()
        if "ST" in name_upper or "*" in name_upper:
            return 5.0
        if code.startswith(("300", "688")):
            return 20.0
        if code.startswith(("4", "8", "92")):
            return 30.0
        return 10.0

    @classmethod
    def _limit_price(cls, *, prev_close: Optional[float], code: str, name: str, direction: str) -> Optional[float]:
        """Resolve a rough daily limit price."""
        if prev_close is None or prev_close <= 0:
            return None
        pct = cls._daily_limit_pct(code=code, name=name) / 100
        multiplier = 1 + pct if direction == "up" else 1 - pct
        return round(prev_close * multiplier + 1e-8, 2)

    @classmethod
    def _is_limit_up_locked(
        cls,
        bar: DiscoveryBacktestBar,
        prev_close: Optional[float],
        *,
        code: str,
        name: str,
    ) -> bool:
        """Return whether the bar looks like a locked limit-up day."""
        limit_up = cls._limit_price(prev_close=prev_close, code=code, name=name, direction="up")
        if limit_up is None or bar.low is None or bar.high is None:
            return False
        tolerance = max(0.01, limit_up * 0.001)
        return bar.low >= limit_up - tolerance and bar.high <= limit_up + tolerance

    @classmethod
    def _is_limit_down_locked(
        cls,
        bar: DiscoveryBacktestBar,
        prev_close: Optional[float],
        *,
        code: str,
        name: str,
    ) -> bool:
        """Return whether the bar looks like a locked limit-down day."""
        limit_down = cls._limit_price(prev_close=prev_close, code=code, name=name, direction="down")
        if limit_down is None or bar.low is None or bar.high is None:
            return False
        tolerance = max(0.01, abs(limit_down) * 0.001)
        return bar.low >= limit_down - tolerance and bar.high <= limit_down + tolerance
