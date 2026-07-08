# -*- coding: utf-8 -*-
"""Schemas for news-driven stock discovery."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class DiscoveryTrigger(BaseModel):
    """One news trigger for a candidate stock."""

    news_id: str
    title: str
    released_at: str
    event_type: str
    sentiment: str
    reason: str
    weight: float
    url: str
    mapping_source: str = "unknown"
    mapping_confidence: float = 0.0


class DiscoveryTradePlan(BaseModel):
    """Backtest-ready trade plan for one candidate."""

    entry_signal: str
    entry_label: str
    rule_id: str
    backtest_signal: str
    decision_signal: str = "wait"
    decision_label: str = "等"
    decision_reason: str = ""
    is_actionable: bool = False
    planned_entry_price: Optional[float] = None
    current_price: Optional[float] = None
    entry_low: Optional[float] = None
    entry_high: Optional[float] = None
    trigger_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    risk_reward: Optional[float] = None
    position_pct: int = 0
    valid_for_days: int = 1
    time_stop_days: int = 5
    exit_rule_id: str = ""
    signal_invalidation_rule: Optional[str] = None
    signal_invalidation_price: Optional[float] = None
    weak_market_action: str = "normal"
    weak_market_position_pct: int = 0
    add_on_rule: Optional[str] = None
    add_on_trigger_price: Optional[float] = None
    add_on_position_pct: int = 0
    invalid_reason: Optional[str] = None
    notes: List[str] = Field(default_factory=list)


class DiscoveryCandidate(BaseModel):
    """Ranked stock candidate."""

    code: str
    name: str
    score: float
    raw_score: float = 0.0
    sentiment: str
    action: str
    confidence: float
    reason: str
    sectors: List[str] = Field(default_factory=list)
    event_types: List[str] = Field(default_factory=list)
    triggers: List[DiscoveryTrigger] = Field(default_factory=list)
    price: Optional[float] = None
    change_pct: Optional[float] = None
    volume_ratio: Optional[float] = None
    turnover_rate: Optional[float] = None
    open_price: Optional[float] = None
    high: Optional[float] = None
    low: Optional[float] = None
    pre_close: Optional[float] = None
    risk_flags: List[str] = Field(default_factory=list)
    mapping_source: str = "unknown"
    mapping_confidence: float = 0.0
    mapping_counts: Dict[str, int] = Field(default_factory=dict)
    technical_context: Dict[str, Any] = Field(default_factory=dict)
    market_filter: Dict[str, Any] = Field(default_factory=dict)
    signal_version: str = ""
    features: Dict[str, Any] = Field(default_factory=dict)
    trade_plan: Optional[DiscoveryTradePlan] = None


class DiscoveryNewsItem(BaseModel):
    """Normalized news item used in discovery."""

    news_id: str
    title: str
    released_at: str
    source: str
    url: str
    tags: List[str] = Field(default_factory=list)
    important: bool = False
    event_type: str
    sentiment: str
    industries: List[str] = Field(default_factory=list)


class DiscoveryResponse(BaseModel):
    """News-driven discovery response."""

    generated_at: str
    source: str
    feed_mode: str
    news_count: int
    total_news_count: int
    candidate_count: int
    next_timestamp: Optional[int] = None
    signal_version: str = ""
    candidates: List[DiscoveryCandidate] = Field(default_factory=list)
    news: List[DiscoveryNewsItem] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class DataQualityAuditItem(BaseModel):
    """One aggregated daily data-quality audit row."""

    audit_date: str
    scope: str
    provider: str
    dataset: str
    total_checked: int
    success_count: int
    failure_count: int
    failure_rate: float
    missing_count: int
    anomaly_high_low_count: int
    zero_amount_count: int
    st_count: int
    suspended_count: int
    limit_up_count: int
    limit_down_count: int
    details: Dict[str, Any] = Field(default_factory=dict)
    updated_at: Optional[str] = None


class DataQualityAuditResponse(BaseModel):
    """Recent data-quality audit summaries."""

    generated_at: str
    days: int
    items: List[DataQualityAuditItem] = Field(default_factory=list)


class DiscoveryDecisionBucket(BaseModel):
    """One grouped signal-decision bucket."""

    bucket: str
    count: int


class DiscoveryEffectivenessSummary(BaseModel):
    """One aggregated effectiveness row."""

    key: str
    signals: int
    win_rate: Optional[float] = None
    avg_return_pct: Optional[float] = None
    false_positive_rate: Optional[float] = None


class DiscoveryDashboardBacktestOverview(BaseModel):
    """Backtest summary fields exposed on the research dashboard."""

    engine_version: str = ""
    snapshot_count: int = 0
    deduped_snapshot_count: int = 0
    duplicate_dropped_count: int = 0
    evaluated_count: int = 0
    completed_count: int = 0
    accepted_count: int = 0
    horizon_days: int = 0
    assumptions: Dict[str, Any] = Field(default_factory=dict)
    status_counts: Dict[str, int] = Field(default_factory=dict)


class DiscoveryDashboardResponse(BaseModel):
    """Research dashboard metrics for recent discovery signals."""

    generated_at: str
    days: int
    today_signal_count: int
    today_decision_distribution: List[DiscoveryDecisionBucket] = Field(default_factory=list)
    backtest_overview: DiscoveryDashboardBacktestOverview = Field(default_factory=DiscoveryDashboardBacktestOverview)
    portfolio_summary: Dict[str, Any] = Field(default_factory=dict)
    rule_summaries: List[DiscoveryRuleBacktestSummary] = Field(default_factory=list)
    event_type_effectiveness: List[DiscoveryEffectivenessSummary] = Field(default_factory=list)
    mapping_source_effectiveness: List[DiscoveryEffectivenessSummary] = Field(default_factory=list)


class DiscoveryBacktestAssumptions(BaseModel):
    """Runtime execution assumptions used by the discovery backtest engine."""

    entry_delay_days: int
    min_hold_days: int
    fill_mode: str
    slippage_bps: float
    commission_bps: float
    stamp_tax_bps: float
    dedupe_same_day: bool
    signal_expiry_days: int
    max_concurrent_positions: int
    max_new_positions_per_day: int
    max_position_pct: int
    max_industry_position_pct: int
    reduce_after_losses: int
    reduced_position_pct: int
    weak_market_max_total_exposure_pct: int
    weak_market_max_position_pct: int
    weak_market_skip_entries: bool


class DiscoveryPortfolioSummary(BaseModel):
    """Portfolio-level summary after position caps are applied."""

    accepted_signals: int
    rejected_signals: int
    accepted_rate: Optional[float] = None
    total_requested_position_pct: int
    total_allocated_position_pct: int
    avg_allocated_position_pct: Optional[float] = None
    realized_return_pct: float
    max_drawdown_pct: float
    loss_streak_reduction_activations: int = 0
    status_counts: Dict[str, int] = Field(default_factory=dict)


class DiscoveryRuleBacktestSummary(BaseModel):
    """Grouped discovery backtest metrics for one rule."""

    rule_id: str
    signals: int
    filled_signals: int = 0
    accepted_signals: int = 0
    filled_rate: Optional[float] = None
    accepted_rate: Optional[float] = None
    win_rate: Optional[float] = None
    avg_return_pct: Optional[float] = None
    avg_portfolio_contribution_pct: Optional[float] = None
    avg_cost_drag_pct: Optional[float] = None
    avg_holding_days: Optional[float] = None
    max_drawdown_pct: Optional[float] = None
    take_profit_hit_rate: Optional[float] = None
    stop_loss_hit_rate: Optional[float] = None


class DiscoveryBacktestResponse(BaseModel):
    """Discovery snapshot backtest response."""

    engine_version: str
    generated_at: str
    snapshot_count: int
    deduped_snapshot_count: int
    duplicate_dropped_count: int
    evaluated_count: int
    completed_count: int
    accepted_count: int
    horizon_days: int
    days: int
    assumptions: DiscoveryBacktestAssumptions
    status_counts: Dict[str, int] = Field(default_factory=dict)
    portfolio_summary: DiscoveryPortfolioSummary
    rule_summaries: List[DiscoveryRuleBacktestSummary] = Field(default_factory=list)
    items: List[Dict[str, Any]] = Field(default_factory=list)
