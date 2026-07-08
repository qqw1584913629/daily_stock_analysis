# -*- coding: utf-8 -*-
"""Schemas for news-driven stock discovery."""

from typing import List, Optional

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
    candidates: List[DiscoveryCandidate] = Field(default_factory=list)
    news: List[DiscoveryNewsItem] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
