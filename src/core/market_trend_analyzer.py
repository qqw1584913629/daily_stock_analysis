# -*- coding: utf-8 -*-
"""Market Trend Analyzer module."""

from dataclasses import dataclass
import logging
from typing import Optional

import pandas as pd

from data_provider import DataFetcherManager

logger = logging.getLogger(__name__)


@dataclass
class MarketTrendResult:
    """MarketTrendResult data structure."""
    region: str  # 'cn' or 'us'

    index_name: str
    index_value: float
    index_change_pct: float

    trend_direction: str
    trend_strength: int
    ma_alignment: str

    ma5: Optional[float]
    ma10: Optional[float]
    ma20: Optional[float]

    price_vs_ma50: float
    is_oversold: bool
    is_overbought: bool

    sentiment_score: int  # 0-100
    sentiment_label: str

    market_advice: str

    impact_on_stocks: str


class MarketTrendAnalyzer:
    """Analyze broad market trend and sentiment for stock analysis."""

    CN_INDICES = {
        'sh': '000001',
        'sz': '399001',
        'cyb': '399006',
        'zxb': '399005',
    }

    US_INDICES = {
        'spx': 'SPX',
        'ixic': 'IXIC',
        'dji': 'DJI',
    }

    def __init__(self, region: str = 'cn'):
        """Initialize the analyzer for a market region."""
        self.region = region
        self.fetcher_manager = DataFetcherManager()
        self.indices = self.CN_INDICES if region == 'cn' else self.US_INDICES
        logger.info(f"大盘趋势分析器初始化完成 (区域：{region})")

    def analyze_market_trend(self) -> Optional[MarketTrendResult]:
        """Analyze market trend helper."""
        main_index_code = list(self.indices.values())[0]
        index_name = list(self.indices.keys())[0].upper()

        try:
            df, source = self.fetcher_manager.get_daily_data(main_index_code, days=60)

            if df is None or df.empty:
                logger.warning(f"无法获取 {index_name} 的 K 线数据")
                return None

            logger.debug("Loaded market trend data for %s from %s", main_index_code, source)
            df = df.copy()

            df['ma5'] = df['close'].rolling(window=5).mean()
            df['ma10'] = df['close'].rolling(window=10).mean()
            df['ma20'] = df['close'].rolling(window=20).mean()
            df['ma50'] = df['close'].rolling(window=50).mean()

            latest = df.iloc[-1]
            prev = df.iloc[-2] if len(df) > 1 else latest

            change_pct = ((latest['close'] - prev['close']) / prev['close'] * 100) if prev['close'] > 0 else 0

            ma_alignment = self._judge_ma_alignment(latest['ma5'], latest['ma10'], latest['ma20'])

            trend_strength = self._calculate_trend_strength(df)

            trend_direction = self._judge_trend_direction(latest, ma_alignment)

            price_vs_ma50 = ((latest['close'] - latest['ma50']) / latest['ma50'] * 100) if latest['ma50'] > 0 else 0

            rsi = self._calculate_rsi(df, period=14)
            is_oversold = rsi < 30
            is_overbought = rsi > 70

            sentiment_score = self._calculate_sentiment(df, change_pct, trend_direction)
            sentiment_label = self._get_sentiment_label(sentiment_score)

            market_advice = self._get_market_advice(trend_direction, trend_strength, sentiment_score)

            impact_on_stocks = self._get_impact_on_stocks(trend_direction, sentiment_score)

            result = MarketTrendResult(
                region=self.region,
                index_name=index_name,
                index_value=float(latest['close']),
                index_change_pct=round(change_pct, 2),
                trend_direction=trend_direction,
                trend_strength=trend_strength,
                ma_alignment=ma_alignment,
                ma5=float(latest['ma5']) if latest['ma5'] else None,
                ma10=float(latest['ma10']) if latest['ma10'] else None,
                ma20=float(latest['ma20']) if latest['ma20'] else None,
                price_vs_ma50=round(price_vs_ma50, 2),
                is_oversold=is_oversold,
                is_overbought=is_overbought,
                sentiment_score=sentiment_score,
                sentiment_label=sentiment_label,
                market_advice=market_advice,
                impact_on_stocks=impact_on_stocks
            )

            logger.info(f"大盘趋势分析完成：{index_name}={latest['close']:.2f} ({change_pct:+.2f}%), "
                       f"趋势：{trend_direction}, 强度：{trend_strength}, 情绪：{sentiment_label}")

            return result

        except Exception as e:
            logger.error(f"大盘趋势分析失败：{e}")
            return None

    def _judge_ma_alignment(self, ma5: float, ma10: float, ma20: float) -> str:
        """Judge moving-average alignment."""
        if ma5 > ma10 > ma20:
            return 'bullish'
        elif ma5 < ma10 < ma20:
            return 'bearish'
        else:
            return 'mixed'

    def _calculate_trend_strength(self, df: pd.DataFrame) -> int:
        """Calculate trend strength on a 0-100 scale."""
        if len(df) < 20:
            return 50

        latest = df.iloc[-1]
        ma5_20d_ago = df.iloc[-20]['ma5'] if 'ma5' in df.columns else df.iloc[-20]['close']

        change_20d = ((latest['close'] - ma5_20d_ago) / ma5_20d_ago * 100) if ma5_20d_ago > 0 else 0

        strength = min(abs(change_20d), 20) * 5
        return int(strength)

    def _judge_trend_direction(self, latest: pd.Series, ma_alignment: str) -> str:
        """Judge trend direction from moving-average alignment."""
        if ma_alignment == 'bullish':
            return 'up'
        elif ma_alignment == 'bearish':
            return 'down'
        else:
            return 'flat'

    def _calculate_rsi(self, df: pd.DataFrame, period: int = 14) -> float:
        """Calculate RSI."""
        if len(df) < period + 1:
            return 50.0

        delta = df['close'].diff()
        gain = delta.where(delta > 0, 0.0).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0.0)).rolling(window=period).mean()

        rs = gain / loss if loss.iloc[-1] > 0 else 0
        rsi = 100 - (100 / (1 + rs))
        return float(rsi.iloc[-1]) if not pd.isna(rsi.iloc[-1]) else 50.0

    def _calculate_sentiment(self, df: pd.DataFrame, change_pct: float, trend_direction: str) -> int:
        """Calculate market sentiment on a 0-100 scale."""
        score = 50

        score += min(max(change_pct * 2, -20), 20)

        if trend_direction == 'up':
            score += 15
        elif trend_direction == 'down':
            score -= 15

        if len(df) > 0:
            latest = df.iloc[-1]
            if latest['close'] > latest.get('ma5', latest['close']):
                score += 10
            else:
                score -= 10

        return max(0, min(100, int(score)))

    def _get_sentiment_label(self, score: int) -> str:
        """Return a localized sentiment label."""
        if score >= 70:
            return '乐观'
        elif score >= 40:
            return '中性'
        else:
            return '悲观'

    def _get_market_advice(self, trend_direction: str, trend_strength: int, sentiment_score: int) -> str:
        """Return localized market advice."""
        if trend_direction == 'up' and sentiment_score >= 60:
            return '积极做多'
        elif trend_direction == 'up' and sentiment_score >= 40:
            return '谨慎做多'
        elif trend_direction == 'flat':
            return '观望'
        elif trend_direction == 'down' and sentiment_score <= 30:
            return '防守'
        else:
            return '谨慎观望'

    def _get_impact_on_stocks(self, trend_direction: str, sentiment_score: int) -> str:
        """Return the trend impact used by stock-level analysis."""
        if trend_direction == 'up' and sentiment_score >= 60:
            return 'positive'
        elif trend_direction == 'down' and sentiment_score <= 40:
            return 'negative'
        else:
            return 'neutral'

    def get_adjusted_bias_threshold(self, base_threshold: float, market_sensitivity: float) -> float:
        """Adjust the bias threshold using current market trend."""
        trend_result = self.analyze_market_trend()

        if trend_result is None:
            return base_threshold

        if trend_result.impact_on_stocks == 'positive':
            adjustment = 1 + (trend_result.sentiment_score / 100 - 0.5) * market_sensitivity
        elif trend_result.impact_on_stocks == 'negative':
            adjustment = 1 - (0.5 - trend_result.sentiment_score / 100) * market_sensitivity
        else:
            adjustment = 1.0

        adjusted = base_threshold * adjustment
        logger.info(f"乖离率阈值调整：{base_threshold:.2f}% -> {adjusted:.2f}% (大盘：{trend_result.trend_direction})")

        return adjusted


def get_market_trend_for_prompt(region: str = 'cn') -> str:
    """Build a localized market-trend paragraph for AI prompts."""
    analyzer = MarketTrendAnalyzer(region=region)
    result = analyzer.analyze_market_trend()

    if result is None:
        return "大盘数据获取失败，请谨慎判断"

    trend_cn = {
        'up': '上涨趋势',
        'down': '下跌趋势',
        'flat': '震荡整理'
    }.get(result.trend_direction, '不明')

    impact_cn = {
        'positive': '正面（适合积极做多）',
        'negative': '负面（建议防守）',
        'neutral': '中性（保持观望）'
    }.get(result.impact_on_stocks, '不明')

    return (
        f"当前大盘环境：{result.index_name}指数 {result.index_value:.2f}点 ({result.index_change_pct:+.2f}%), "
        f"趋势：{trend_cn} (强度：{result.trend_strength}/100), "
        f"均线排列：{result.ma_alignment}, "
        f"市场情绪：{result.sentiment_label} ({result.sentiment_score}分), "
        f"对个股影响：{impact_cn}"
    )
