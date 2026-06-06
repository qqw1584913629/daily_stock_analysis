"""
Data models for news intelligence module
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Dict, Optional


@dataclass
class NewsItem:
    """Raw news item from data source"""

    news_id: str  # Unique identifier (URL hash or source ID)
    title: str
    content: str  # Full content or snippet
    source: str  # Source name (e.g., "东方财富", "新浪财经")
    url: str
    published_at: datetime
    collected_at: datetime = field(default_factory=datetime.now)

    # Metadata
    author: Optional[str] = None
    tags: List[str] = field(default_factory=list)

    def __post_init__(self):
        """Validate required fields"""
        if not self.news_id:
            raise ValueError("news_id is required")
        if not self.title:
            raise ValueError("title is required")
        if not self.url:
            raise ValueError("url is required")


@dataclass
class NewsSignal:
    """Trading signal generated from news analysis"""

    # News reference
    news_id: str
    title: str
    source: str
    published_at: datetime
    collected_at: datetime

    # Analysis results
    event_type: str  # 政策/财报/行业/突发
    sentiment: str  # bullish/bearish/neutral
    confidence: float  # 0-1

    # Impact scope
    affected_sectors: List[str] = field(default_factory=list)  # ["新能源", "半导体"]
    affected_stocks: List[Dict[str, str]] = field(
        default_factory=list
    )  # [{"code": "600519", "name": "贵州茅台", "impact": "positive"}]

    # Impact assessment
    impact_level: str = "minor"  # major/moderate/minor
    time_horizon: str = "short"  # short/medium/long
    reasoning: str = ""  # LLM analysis reasoning

    # Notification status
    notified: bool = False
    notified_at: Optional[datetime] = None

    created_at: datetime = field(default_factory=datetime.now)

    def __post_init__(self):
        """Validate fields"""
        if self.sentiment not in ["bullish", "bearish", "neutral"]:
            raise ValueError(f"Invalid sentiment: {self.sentiment}")
        if not 0 <= self.confidence <= 1:
            raise ValueError(f"Confidence must be 0-1, got {self.confidence}")
        if self.event_type not in ["政策", "财报", "行业", "突发"]:
            raise ValueError(f"Invalid event_type: {self.event_type}")
        if self.impact_level not in ["major", "moderate", "minor"]:
            raise ValueError(f"Invalid impact_level: {self.impact_level}")
        if self.time_horizon not in ["short", "medium", "long"]:
            raise ValueError(f"Invalid time_horizon: {self.time_horizon}")

    def to_dict(self) -> Dict:
        """Convert to dictionary for database storage"""
        return {
            "news_id": self.news_id,
            "title": self.title,
            "source": self.source,
            "published_at": self.published_at,
            "collected_at": self.collected_at,
            "event_type": self.event_type,
            "sentiment": self.sentiment,
            "confidence": self.confidence,
            "affected_sectors": self.affected_sectors,
            "affected_stocks": self.affected_stocks,
            "impact_level": self.impact_level,
            "time_horizon": self.time_horizon,
            "reasoning": self.reasoning,
            "notified": self.notified,
            "notified_at": self.notified_at,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "NewsSignal":
        """Create from dictionary"""
        return cls(
            news_id=data["news_id"],
            title=data["title"],
            source=data["source"],
            published_at=data["published_at"],
            collected_at=data["collected_at"],
            event_type=data["event_type"],
            sentiment=data["sentiment"],
            confidence=data["confidence"],
            affected_sectors=data.get("affected_sectors", []),
            affected_stocks=data.get("affected_stocks", []),
            impact_level=data.get("impact_level", "minor"),
            time_horizon=data.get("time_horizon", "short"),
            reasoning=data.get("reasoning", ""),
            notified=data.get("notified", False),
            notified_at=data.get("notified_at"),
            created_at=data.get("created_at", datetime.now()),
        )
