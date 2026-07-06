# -*- coding: utf-8 -*-
"""
因子计算器 - 计算各维度因子得分
"""

import logging
from typing import Dict
import yaml
import os
from src.stock_analyzer import StockTrendAnalyzer, TrendStatus, MACDStatus, RSIStatus
from .data_fetcher import QuantDataFetcher

logger = logging.getLogger(__name__)


class FactorCalculator:
    """因子计算器"""

    def __init__(self, config_path: str = None):
        """初始化"""
        if config_path is None:
            config_path = os.path.join(
                os.path.dirname(__file__), 'config', 'factor_config.yaml'
            )

        with open(config_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f)

        self.analyzer = StockTrendAnalyzer()
        self.data_fetcher = QuantDataFetcher()
        from src.storage import get_db

        self.db_manager = get_db()

    def calculate_technical_score(self, code: str, df_daily) -> float:
        """
        计算技术因子得分（0-100）

        Args:
            code: 股票代码
            df_daily: 日线数据

        Returns:
            技术得分（0-35分，对应35%权重）
        """
        try:
            # 使用现有的趋势分析
            result = self.analyzer.analyze(df_daily, code)

            weights = self.config['technical_factors']
            score = 0

            # 1. 趋势强度 (0-10分)
            trend_score = result.trend_strength / 10  # 转换为0-10
            score += trend_score * weights['trend_strength'] * 35

            # 2. 动量因子 (0-8分) - 基于近期涨跌幅
            if len(df_daily) >= 20:
                momentum_5d = (df_daily['close'].iloc[-1] / df_daily['close'].iloc[-6] - 1) * 100
                momentum_20d = (df_daily['close'].iloc[-1] / df_daily['close'].iloc[-21] - 1) * 100
                momentum_score = min(8, max(0, (momentum_5d * 0.6 + momentum_20d * 0.4) / 2))
                score += momentum_score * weights['momentum'] * 35 / 8

            # 3. MACD强度 (0-7分)
            macd_score = 0
            if result.macd_status == MACDStatus.GOLDEN_CROSS_ZERO:
                macd_score = 7
            elif result.macd_status == MACDStatus.GOLDEN_CROSS:
                macd_score = 6
            elif result.macd_status == MACDStatus.BULLISH:
                macd_score = 5
            elif result.macd_status == MACDStatus.CROSSING_UP:
                macd_score = 4
            score += macd_score * weights['macd_strength'] * 35 / 7

            # 4. RSI相对强弱 (0-5分) - 50-70最佳，使用RSI(12)
            rsi_score = 0
            rsi = result.rsi_12  # 使用中期RSI
            if 50 <= rsi <= 70:
                rsi_score = 5
            elif 40 <= rsi < 50 or 70 < rsi <= 75:
                rsi_score = 3
            elif 30 <= rsi < 40 or 75 < rsi <= 80:
                rsi_score = 1
            score += rsi_score * weights['rsi_score'] * 35 / 5

            # 5. 量价配合度 (0-5分)
            volume_score = 0
            if result.volume_status.value in ['放量上涨', '缩量回调']:
                volume_score = 5
            elif result.volume_status.value == '量能正常':
                volume_score = 3
            score += volume_score * weights['volume_price'] * 35 / 5

            return min(35, max(0, score))

        except Exception as e:
            logger.warning(f"计算{code}技术得分失败: {e}")
            return 0

    def calculate_fundamental_score(self, code: str) -> float:
        """
        计算基本面因子得分（0-25）

        Args:
            code: 股票代码

        Returns:
            基本面得分（0-25分，对应25%权重）
        """
        try:
            data = self.data_fetcher.get_fundamental_data(code)
            if not data:
                return 0

            weights = self.config['fundamental_factors']
            score = 0

            # 1. 盈利能力 - ROE (0-8分)
            roe = data.get('roe', 0)
            roe_score = min(8, max(0, roe / 2.5))  # ROE>=20%得满分
            score += roe_score * weights['profitability'] * 25 / 8

            # 2. 成长性 (0-7分)
            revenue_growth = data.get('revenue_growth', 0)
            profit_growth = data.get('profit_growth', 0)
            growth_score = min(7, max(0, (revenue_growth + profit_growth) / 10))
            score += growth_score * weights['growth'] * 25 / 7

            # 3. 财务健康 (0-5分)
            debt_ratio = data.get('debt_ratio', 100)
            health_score = min(5, max(0, (100 - debt_ratio) / 10))
            score += health_score * weights['financial_health'] * 25 / 5

            return min(25, max(0, score))

        except Exception as e:
            logger.warning(f"计算{code}基本面得分失败: {e}")
            return 0

    def calculate_capital_score(self, code: str) -> float:
        """
        计算资金流向因子得分（0-20）

        Args:
            code: 股票代码

        Returns:
            资金流得分（0-20分，对应20%权重）
        """
        try:
            data = self.data_fetcher.get_capital_flow_data(code)
            if not data:
                return 0

            weights = self.config['capital_factors']
            score = 0

            # 1. 主力资金净流入 (0-8分)
            main_inflow_ratio = data.get('main_inflow_ratio', 0)
            inflow_score = min(8, max(0, main_inflow_ratio * 2))
            score += inflow_score * weights['main_inflow'] * 20 / 8

            return min(20, max(0, score))

        except Exception as e:
            logger.warning(f"计算{code}资金流得分失败: {e}")
            return 0

    def calculate_sentiment_score(self, code: str) -> float:
        """
        计算新闻情绪因子得分（0-100）

        Args:
            code: 股票代码

        Returns:
            情绪得分（0-100，50为中性）
        """
        try:
            # Try to use news intelligence sentiment provider
            from src.news_intel.sentiment_provider import SentimentProvider

            provider = SentimentProvider(self.db_manager)
            score = provider.get_sentiment_score(code, lookback_hours=24)
            logger.debug(f"{code} 新闻情绪评分: {score:.1f}")
            return score

        except ImportError:
            # News intelligence module not available
            logger.debug(f"{code} 新闻情报模块未启用，返回中性评分")
            return 50.0
        except Exception as e:
            # Fallback to neutral on error
            logger.warning(f"获取{code}情绪评分失败: {e}")
            return 50.0
