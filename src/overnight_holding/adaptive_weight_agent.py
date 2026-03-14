# -*- coding: utf-8 -*-
"""
===================================
Adaptive Weight Agent - LLM动态权重调整
===================================

根据市场环境动态调整评分权重，包括：
- 市场环境识别（牛市/熊市/震荡）
- 波动率分析
- 情绪指标
- LLM推理权重调整
"""

import logging
from typing import Dict, Any, Optional
from dataclasses import dataclass
import json

logger = logging.getLogger(__name__)


@dataclass
class MarketEnvironment:
    """Market environment data"""
    index_change_5d: float  # 大盘5日涨跌幅（%）
    index_change_20d: float  # 大盘20日涨跌幅（%）
    volatility: float  # 波动率
    sentiment: str  # 市场情绪（乐观/谨慎/恐慌）
    trend: str  # 市场趋势（牛市/熊市/震荡）


class AdaptiveWeightAgent:
    """
    Adaptive weight agent using LLM

    Features:
    1. Analyze market environment
    2. Use LLM to recommend weight adjustments
    3. Apply rule-based constraints
    4. Log reasoning process
    """

    def __init__(self, llm_client=None):
        """
        Initialize adaptive weight agent

        Args:
            llm_client: LLM client (Router or similar)
        """
        self.llm_client = llm_client

        # Default weights
        self.default_weights = {
            'tech': 0.50,
            'news': 0.30,
            'fund': 0.10,
            'sector': 0.10,
        }

    def adjust_weights(
        self,
        market_env: Dict[str, Any],
        current_weights: Optional[Dict[str, float]] = None
    ) -> Dict[str, float]:
        """
        Adjust weights based on market environment

        Args:
            market_env: Market environment dict with keys:
                - index_change_5d: 5-day index change (%)
                - index_change_20d: 20-day index change (%)
                - volatility: Volatility
                - sentiment: Market sentiment
            current_weights: Current weights, defaults to default_weights

        Returns:
            Adjusted weights dict
        """
        if current_weights is None:
            current_weights = self.default_weights.copy()

        # Parse market environment
        env = self._parse_market_env(market_env)

        logger.info(f"Market environment: trend={env.trend}, sentiment={env.sentiment}, "
                   f"volatility={env.volatility:.3f}")

        # Try LLM-based adjustment first
        if self.llm_client:
            try:
                adjusted_weights = self._llm_adjust_weights(env, current_weights)
                logger.info(f"LLM adjusted weights: {adjusted_weights}")
                return adjusted_weights
            except Exception as e:
                logger.warning(f"LLM adjustment failed: {e}, using rule-based fallback")

        # Fallback to rule-based adjustment
        adjusted_weights = self._rule_based_adjust(env, current_weights)
        logger.info(f"Rule-based adjusted weights: {adjusted_weights}")

        return adjusted_weights

    def _parse_market_env(self, market_env: Dict[str, Any]) -> MarketEnvironment:
        """
        Parse market environment dict to MarketEnvironment object

        Args:
            market_env: Market environment dict

        Returns:
            MarketEnvironment object
        """
        index_change_5d = market_env.get('index_change_5d', 0.0)
        index_change_20d = market_env.get('index_change_20d', 0.0)
        volatility = market_env.get('volatility', 0.02)
        sentiment = market_env.get('sentiment', '谨慎')

        # Determine trend
        if index_change_20d > 10:
            trend = '牛市'
        elif index_change_20d < -10:
            trend = '熊市'
        else:
            trend = '震荡'

        return MarketEnvironment(
            index_change_5d=index_change_5d,
            index_change_20d=index_change_20d,
            volatility=volatility,
            sentiment=sentiment,
            trend=trend,
        )

    def _llm_adjust_weights(
        self,
        env: MarketEnvironment,
        current_weights: Dict[str, float]
    ) -> Dict[str, float]:
        """
        Use LLM to adjust weights

        Args:
            env: MarketEnvironment object
            current_weights: Current weights

        Returns:
            Adjusted weights dict
        """
        # Build prompt
        prompt = self._build_llm_prompt(env, current_weights)

        # Call LLM
        messages = [{"role": "user", "content": prompt}]

        response = self.llm_client.chat(
            messages=messages,
            temperature=0.3,
            max_tokens=500,
        )

        if not response or not response.choices:
            raise ValueError("Empty LLM response")

        response_text = response.choices[0].message.content

        # Parse response
        adjusted_weights = self._parse_llm_response(response_text)

        # Validate and normalize
        adjusted_weights = self._validate_weights(adjusted_weights)

        return adjusted_weights

    def _build_llm_prompt(
        self,
        env: MarketEnvironment,
        current_weights: Dict[str, float]
    ) -> str:
        """
        Build LLM prompt for weight adjustment

        Args:
            env: MarketEnvironment object
            current_weights: Current weights

        Returns:
            Prompt string
        """
        prompt = f"""你是一位专业的量化策略分析师，请根据当前市场环境调整选股评分权重。

【当前市场环境】
- 市场趋势: {env.trend}
- 大盘5日涨跌: {env.index_change_5d:.2f}%
- 大盘20日涨跌: {env.index_change_20d:.2f}%
- 波动率: {env.volatility:.3f}
- 市场情绪: {env.sentiment}

【当前权重配置】
- 技术分析(tech): {current_weights['tech']:.2f}
- 新闻情绪(news): {current_weights['news']:.2f}
- 资金流向(fund): {current_weights['fund']:.2f}
- 板块联动(sector): {current_weights['sector']:.2f}

【调整原则】
1. 牛市：提高技术面权重（趋势为王），降低新闻面
2. 熊市：提高新闻面权重（避雷为主），降低技术面
3. 震荡：均衡配置，适当提高资金流向权重
4. 高波动：降低技术面，提高新闻和资金面
5. 低波动：提高技术面，降低新闻面

【输出格式】
请严格按照以下JSON格式输出，不要添加任何其他内容：
{{
  "tech": 0.50,
  "news": 0.30,
  "fund": 0.10,
  "sector": 0.10,
  "reasoning": "调整理由（50字以内）"
}}

现在开始调整："""

        return prompt

    def _parse_llm_response(self, response_text: str) -> Dict[str, float]:
        """
        Parse LLM response to weights dict

        Args:
            response_text: LLM response text

        Returns:
            Weights dict
        """
        try:
            # Remove markdown code blocks if present
            response_text = response_text.strip()
            if response_text.startswith("```"):
                lines = response_text.split("\n")
                response_text = "\n".join(lines[1:-1])

            # Parse JSON
            data = json.loads(response_text)

            weights = {
                'tech': float(data.get('tech', 0.5)),
                'news': float(data.get('news', 0.3)),
                'fund': float(data.get('fund', 0.1)),
                'sector': float(data.get('sector', 0.1)),
            }

            # Log reasoning if present
            if 'reasoning' in data:
                logger.info(f"LLM reasoning: {data['reasoning']}")

            return weights

        except Exception as e:
            logger.debug(f"Failed to parse LLM response: {e}")
            logger.debug(f"Response text: {response_text[:200]}")
            raise ValueError(f"Invalid LLM response format: {e}")

    def _rule_based_adjust(
        self,
        env: MarketEnvironment,
        current_weights: Dict[str, float]
    ) -> Dict[str, float]:
        """
        Rule-based weight adjustment (fallback)

        Args:
            env: MarketEnvironment object
            current_weights: Current weights

        Returns:
            Adjusted weights dict
        """
        weights = current_weights.copy()

        # Rule 1: Trend-based adjustment
        if env.trend == '牛市':
            # Bull market: increase tech, decrease news
            weights['tech'] = 0.60
            weights['news'] = 0.20
            weights['fund'] = 0.10
            weights['sector'] = 0.10

        elif env.trend == '熊市':
            # Bear market: increase news, decrease tech
            weights['tech'] = 0.40
            weights['news'] = 0.40
            weights['fund'] = 0.10
            weights['sector'] = 0.10

        else:
            # Sideways: balanced
            weights['tech'] = 0.45
            weights['news'] = 0.30
            weights['fund'] = 0.15
            weights['sector'] = 0.10

        # Rule 2: Volatility adjustment
        if env.volatility > 0.03:
            # High volatility: reduce tech, increase news and fund
            weights['tech'] = max(0.35, weights['tech'] - 0.10)
            weights['news'] = min(0.45, weights['news'] + 0.05)
            weights['fund'] = min(0.20, weights['fund'] + 0.05)

        # Normalize
        weights = self._validate_weights(weights)

        return weights

    def _validate_weights(self, weights: Dict[str, float]) -> Dict[str, float]:
        """
        Validate and normalize weights

        Args:
            weights: Weights dict

        Returns:
            Validated and normalized weights
        """
        # Ensure all keys present
        required_keys = ['tech', 'news', 'fund', 'sector']
        for key in required_keys:
            if key not in weights:
                weights[key] = self.default_weights[key]

        # Ensure positive
        for key in weights:
            weights[key] = max(0.0, weights[key])

        # Normalize to sum=1.0
        total = sum(weights.values())
        if total > 0:
            for key in weights:
                weights[key] = weights[key] / total

        # Round to 2 decimals
        for key in weights:
            weights[key] = round(weights[key], 2)

        return weights


if __name__ == "__main__":
    # Test code
    import sys
    import os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

    from src.logging_config import setup_logging
    setup_logging(log_prefix="adaptive_weight_test", debug=True)

    print("\n=== Adaptive Weight Agent Test ===")

    agent = AdaptiveWeightAgent()

    # Test scenarios
    test_scenarios = [
        {
            'name': '牛市环境',
            'env': {
                'index_change_5d': 5.0,
                'index_change_20d': 15.0,
                'volatility': 0.02,
                'sentiment': '乐观',
            }
        },
        {
            'name': '熊市环境',
            'env': {
                'index_change_5d': -3.0,
                'index_change_20d': -12.0,
                'volatility': 0.03,
                'sentiment': '恐慌',
            }
        },
        {
            'name': '震荡环境',
            'env': {
                'index_change_5d': 1.0,
                'index_change_20d': 2.0,
                'volatility': 0.025,
                'sentiment': '谨慎',
            }
        },
        {
            'name': '高波动环境',
            'env': {
                'index_change_5d': -2.0,
                'index_change_20d': 3.0,
                'volatility': 0.04,
                'sentiment': '谨慎',
            }
        },
    ]

    for scenario in test_scenarios:
        print(f"\n[Test] {scenario['name']}")
        print(f"  Environment: {scenario['env']}")

        adjusted_weights = agent.adjust_weights(scenario['env'])

        print(f"  Adjusted weights:")
        print(f"    tech={adjusted_weights['tech']:.2f}, "
              f"news={adjusted_weights['news']:.2f}, "
              f"fund={adjusted_weights['fund']:.2f}, "
              f"sector={adjusted_weights['sector']:.2f}")

    print("\nTest completed")
