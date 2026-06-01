"""
统一信号模型

全项目共享的信号/决策/评分类型，消除 analyzer、notification、backtest、
overnight_holding、quantitative 等模块之间的语义漂移。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple


# ============================================================
# 核心枚举
# ============================================================


class DecisionType(str, Enum):
    """买卖决策类型"""
    STRONG_BUY = "strong_buy"
    BUY = "buy"
    HOLD = "hold"
    REDUCE = "reduce"
    SELL = "sell"
    STRONG_SELL = "strong_sell"
    WATCH = "watch"

    @classmethod
    def from_advice(cls, advice: str) -> "DecisionType":
        """将中文操作建议映射为决策类型"""
        mapping = {
            "强烈买入": cls.STRONG_BUY,
            "买入": cls.BUY,
            "加仓": cls.BUY,
            "持有": cls.HOLD,
            "观望": cls.WATCH,
            "减仓": cls.REDUCE,
            "卖出": cls.SELL,
            "强烈卖出": cls.STRONG_SELL,
        }
        return mapping.get(advice, cls.WATCH)

    def to_chinese(self) -> str:
        """中文展示"""
        mapping = {
            self.STRONG_BUY: "强烈买入",
            self.BUY: "买入",
            self.HOLD: "持有",
            self.REDUCE: "减仓",
            self.SELL: "卖出",
            self.STRONG_SELL: "强烈卖出",
            self.WATCH: "观望",
        }
        return mapping.get(self, "观望")


class TrendDirection(str, Enum):
    """趋势方向"""
    STRONG_BULLISH = "strong_bullish"
    BULLISH = "bullish"
    NEUTRAL = "neutral"
    BEARISH = "bearish"
    STRONG_BEARISH = "strong_bearish"

    @classmethod
    def from_chinese(cls, text: str) -> "TrendDirection":
        mapping = {
            "强烈看多": cls.STRONG_BULLISH,
            "看多": cls.BULLISH,
            "震荡": cls.NEUTRAL,
            "看空": cls.BEARISH,
            "强烈看空": cls.STRONG_BEARISH,
        }
        for key, val in mapping.items():
            if key in text:
                return val
        return cls.NEUTRAL

    def to_chinese(self) -> str:
        mapping = {
            self.STRONG_BULLISH: "强烈看多",
            self.BULLISH: "看多",
            self.NEUTRAL: "震荡",
            self.BEARISH: "看空",
            self.STRONG_BEARISH: "强烈看空",
        }
        return mapping.get(self, "震荡")


class RiskLevel(str, Enum):
    """风险等级"""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    EXTREME = "extreme"

    def to_chinese(self) -> str:
        return {"low": "低", "medium": "中", "high": "高", "extreme": "极高"}.get(self, "中")


class MarketRegime(str, Enum):
    """市场状态"""
    BULL = "bull"
    RANGE = "range"
    BEAR = "bear"

    @classmethod
    def from_label(cls, label: str | None) -> "MarketRegime":
        if not label:
            return cls.RANGE
        label = label.lower().strip()
        if label in ("bull", "bullish", "牛市", "trading_up", "trending"):
            return cls.BULL
        if label in ("bear", "bearish", "弱市", "熊市", "trading_down"):
            return cls.BEAR
        return cls.RANGE


class SentimentLabel(str, Enum):
    """情绪标签"""
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"

    @classmethod
    def from_chinese(cls, text: str) -> "SentimentLabel":
        mapping = {
            "正面": cls.POSITIVE,
            "偏正面": cls.POSITIVE,
            "中性": cls.NEUTRAL,
            "偏负面": cls.NEGATIVE,
            "负面": cls.NEGATIVE,
        }
        for key, val in mapping.items():
            if key in text:
                return val
        return cls.NEUTRAL

    def to_chinese(self) -> str:
        return {"positive": "正面", "neutral": "中性", "negative": "负面"}.get(self.value, "中性")


class ConfidenceLabel(str, Enum):
    """置信度"""
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


# ============================================================
# 通用信号模型
# ============================================================


@dataclass
class StockSignal:
    """
    统一股票信号

    分析器、多因子、一夜持股、大盘复盘都产出这个结构。
    """
    code: str
    name: str

    # 核心决策
    decision: DecisionType = DecisionType.HOLD
    decision_confidence: ConfidenceLabel = ConfidenceLabel.MEDIUM

    # 综合评分 (0-100)
    composite_score: float = 50.0

    # 趋势
    trend: TrendDirection = TrendDirection.NEUTRAL
    trend_score: float = 50.0  # 技术维度得分

    # 基本面
    fundamental_score: Optional[float] = None

    # 资金面
    capital_score: Optional[float] = None

    # 情绪面
    sentiment_score: Optional[float] = None
    sentiment_label: SentimentLabel = SentimentLabel.NEUTRAL

    # 风险
    risk_level: RiskLevel = RiskLevel.MEDIUM
    risk_score: Optional[float] = None  # 分数越高越安全

    # 板块/相对强度
    sector_score: Optional[float] = None

    # 各维度原始分数（保留调试信息）
    raw_scores: Dict[str, float] = field(default_factory=dict)

    def get_advice_chinese(self) -> str:
        return self.decision.to_chinese()

    def get_trend_chinese(self) -> str:
        return self.trend.to_chinese()

    def is_buy_signal(self) -> bool:
        return self.decision in (DecisionType.STRONG_BUY, DecisionType.BUY)

    def is_sell_signal(self) -> bool:
        return self.decision in (DecisionType.SELL, DecisionType.STRONG_SELL)


# ============================================================
# 辅助函数
# ============================================================


def score_to_decision(score: float, buy_threshold: float = 65.0, sell_threshold: float = 35.0) -> DecisionType:
    """将 0-100 综合分映射为决策类型"""
    if score >= 85:
        return DecisionType.STRONG_BUY
    if score >= buy_threshold:
        return DecisionType.BUY
    if score <= 20:
        return DecisionType.STRONG_SELL
    if score <= sell_threshold:
        return DecisionType.SELL
    if score >= 50:
        return DecisionType.HOLD
    return DecisionType.REDUCE


def score_to_risk_level(score: float) -> RiskLevel:
    """将 0-100 风险分映射为等级"""
    if score >= 80:
        return RiskLevel.LOW
    if score >= 50:
        return RiskLevel.MEDIUM
    if score >= 25:
        return RiskLevel.HIGH
    return RiskLevel.EXTREME


def score_to_confidence(score: float) -> ConfidenceLabel:
    if score >= 70:
        return ConfidenceLabel.HIGH
    if score >= 40:
        return ConfidenceLabel.MEDIUM
    return ConfidenceLabel.LOW
