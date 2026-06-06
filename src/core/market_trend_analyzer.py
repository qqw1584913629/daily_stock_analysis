# -*- coding: utf-8 -*-
"""
===================================
大盘趋势分析器 - 市场敏感度评估
===================================

职责：
1. 分析大盘趋势（上证/深证/创业板指 或 标普 500/纳指）
2. 计算市场敏感度分数
3. 为个股分析提供大盘环境参考
"""

import logging
from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

from data_provider import DataFetcherManager

logger = logging.getLogger(__name__)


@dataclass
class MarketTrendResult:
    """大盘趋势分析结果"""
    # 市场区域
    region: str  # 'cn' or 'us'

    # 主要指数
    index_name: str
    index_value: float
    index_change_pct: float

    # 趋势判断
    trend_direction: str  # 'up' 上涨趋势 / 'down' 下跌趋势 / 'flat' 震荡
    trend_strength: int  # 趋势强度 0-100
    ma_alignment: str  # 'bullish' 多头 / 'bearish' 空头 / 'mixed' 缠绕

    # 均线数据
    ma5: Optional[float]
    ma10: Optional[float]
    ma20: Optional[float]

    # 位置判断
    price_vs_ma50: float  # 相对 50 日均线位置（%）
    is_oversold: bool  # 是否超卖
    is_overbought: bool  # 是否超买

    # 市场情绪
    sentiment_score: int  # 0-100
    sentiment_label: str  # '乐观' / '中性' / '悲观'

    # 操作建议
    market_advice: str  # '积极做多' / '谨慎做多' / '观望' / '防守'

    # 对个股分析的影响
    impact_on_stocks: str  # 'positive' 正面 / 'negative' 负面 / 'neutral' 中性


class MarketTrendAnalyzer:
    """
    大盘趋势分析器

    核心功能：
    1. 获取主要指数数据
    2. 计算均线排列和趋势强度
    3. 判断市场情绪
    4. 给出个股操作建议
    """

    # A 股主要指数
    CN_INDICES = {
        'sh': '000001',  # 上证指数
        'sz': '399001',  # 深证成指
        'cyb': '399006',  # 创业板指
        'zxb': '399005',  # 中小板指
    }

    # 美股主要指数
    US_INDICES = {
        'spx': 'SPX',  # 标普 500
        'ixic': 'IXIC',  # 纳斯达克
        'dji': 'DJI',  # 道琼斯
    }

    def __init__(self, region: str = 'cn'):
        """
        初始化分析器

        Args:
            region: 市场区域 'cn' 或 'us'
        """
        self.region = region
        self.fetcher_manager = DataFetcherManager()
        self.indices = self.CN_INDICES if region == 'cn' else self.US_INDICES
        logger.info(f"大盘趋势分析器初始化完成 (区域：{region})")

    def analyze_market_trend(self) -> Optional[MarketTrendResult]:
        """
        分析大盘趋势

        Returns:
            MarketTrendResult 或 None（如果分析失败）
        """
        # 获取主要指数数据（以上证指数/标普 500 为主）
        main_index_code = list(self.indices.values())[0]
        index_name = list(self.indices.keys())[0].upper()

        try:
            # 获取指数 K 线数据
            klines = self.fetcher_manager.get_historical_klines(
                main_index_code,
                period='daily',
                days=60  # 获取 60 天数据用于计算均线
            )

            if klines is None or len(klines) == 0:
                logger.warning(f"无法获取 {index_name} 的 K 线数据")
                return None

            # 转换为 DataFrame
            df = pd.DataFrame(klines)

            # 计算均线
            df['ma5'] = df['close'].rolling(window=5).mean()
            df['ma10'] = df['close'].rolling(window=10).mean()
            df['ma20'] = df['close'].rolling(window=20).mean()
            df['ma50'] = df['close'].rolling(window=50).mean()

            # 获取最新数据
            latest = df.iloc[-1]
            prev = df.iloc[-2] if len(df) > 1 else latest

            # 计算涨跌幅
            change_pct = ((latest['close'] - prev['close']) / prev['close'] * 100) if prev['close'] > 0 else 0

            # 判断均线排列
            ma_alignment = self._judge_ma_alignment(latest['ma5'], latest['ma10'], latest['ma20'])

            # 计算趋势强度
            trend_strength = self._calculate_trend_strength(df)

            # 判断趋势方向
            trend_direction = self._judge_trend_direction(latest, ma_alignment)

            # 计算相对 50 日均线位置
            price_vs_ma50 = ((latest['close'] - latest['ma50']) / latest['ma50'] * 100) if latest['ma50'] > 0 else 0

            # 判断超买超卖（简化版 RSI）
            rsi = self._calculate_rsi(df, period=14)
            is_oversold = rsi < 30
            is_overbought = rsi > 70

            # 计算市场情绪分数
            sentiment_score = self._calculate_sentiment(df, change_pct, trend_direction)
            sentiment_label = self._get_sentiment_label(sentiment_score)

            # 给出市场建议
            market_advice = self._get_market_advice(trend_direction, trend_strength, sentiment_score)

            # 判断对个股的影响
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
        """判断均线排列状态"""
        if ma5 > ma10 > ma20:
            return 'bullish'  # 多头排列
        elif ma5 < ma10 < ma20:
            return 'bearish'  # 空头排列
        else:
            return 'mixed'  # 缠绕

    def _calculate_trend_strength(self, df: pd.DataFrame) -> int:
        """计算趋势强度（0-100）"""
        if len(df) < 20:
            return 50

        latest = df.iloc[-1]
        ma5_20d_ago = df.iloc[-20]['ma5'] if 'ma5' in df.columns else df.iloc[-20]['close']

        # 计算 20 日涨幅
        change_20d = ((latest['close'] - ma5_20d_ago) / ma5_20d_ago * 100) if ma5_20d_ago > 0 else 0

        # 强度 = min(|涨幅 |, 20) * 5，最大 100
        strength = min(abs(change_20d), 20) * 5
        return int(strength)

    def _judge_trend_direction(self, latest: pd.Series, ma_alignment: str) -> str:
        """判断趋势方向"""
        if ma_alignment == 'bullish':
            return 'up'
        elif ma_alignment == 'bearish':
            return 'down'
        else:
            return 'flat'

    def _calculate_rsi(self, df: pd.DataFrame, period: int = 14) -> float:
        """计算 RSI 指标"""
        if len(df) < period + 1:
            return 50.0

        delta = df['close'].diff()
        gain = delta.where(delta > 0, 0.0).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0.0)).rolling(window=period).mean()

        rs = gain / loss if loss.iloc[-1] > 0 else 0
        rsi = 100 - (100 / (1 + rs))
        return float(rsi.iloc[-1]) if not pd.isna(rsi.iloc[-1]) else 50.0

    def _calculate_sentiment(self, df: pd.DataFrame, change_pct: float, trend_direction: str) -> int:
        """计算市场情绪分数（0-100）"""
        score = 50  # 基准分

        # 今日涨跌幅影响（±20 分）
        score += min(max(change_pct * 2, -20), 20)

        # 趋势方向影响（±15 分）
        if trend_direction == 'up':
            score += 15
        elif trend_direction == 'down':
            score -= 15

        # 均线排列影响（±15 分）
        if len(df) > 0:
            latest = df.iloc[-1]
            if latest['close'] > latest.get('ma5', latest['close']):
                score += 10
            else:
                score -= 10

        return max(0, min(100, int(score)))

    def _get_sentiment_label(self, score: int) -> str:
        """获取情绪标签"""
        if score >= 70:
            return '乐观'
        elif score >= 40:
            return '中性'
        else:
            return '悲观'

    def _get_market_advice(self, trend_direction: str, trend_strength: int, sentiment_score: int) -> str:
        """给出市场建议"""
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
        """判断对个股的影响"""
        if trend_direction == 'up' and sentiment_score >= 60:
            return 'positive'
        elif trend_direction == 'down' and sentiment_score <= 40:
            return 'negative'
        else:
            return 'neutral'

    def get_adjusted_bias_threshold(self, base_threshold: float, market_sensitivity: float) -> float:
        """
        根据大盘趋势调整乖离率阈值

        Args:
            base_threshold: 基础乖离率阈值
            market_sensitivity: 市场敏感度（0-1，1 表示高度敏感）

        Returns:
            调整后的乖离率阈值
        """
        trend_result = self.analyze_market_trend()

        if trend_result is None:
            return base_threshold

        # 根据大盘趋势调整阈值
        if trend_result.impact_on_stocks == 'positive':
            # 牛市放宽阈值（允许追高）
            adjustment = 1 + (trend_result.sentiment_score / 100 - 0.5) * market_sensitivity
        elif trend_result.impact_on_stocks == 'negative':
            # 熊市收紧阈值（严禁追高）
            adjustment = 1 - (0.5 - trend_result.sentiment_score / 100) * market_sensitivity
        else:
            adjustment = 1.0

        adjusted = base_threshold * adjustment
        logger.info(f"乖离率阈值调整：{base_threshold:.2f}% -> {adjusted:.2f}% (大盘：{trend_result.trend_direction})")

        return adjusted


def get_market_trend_for_prompt(region: str = 'cn') -> str:
    """
    生成用于 AI 提示词的大盘趋势描述

    Args:
        region: 市场区域

    Returns:
        大盘趋势描述文本
    """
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
