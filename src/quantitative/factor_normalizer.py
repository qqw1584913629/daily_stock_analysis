# -*- coding: utf-8 -*-
"""
因子标准化与加权评分模块
"""

import logging
from typing import Dict, List, Optional
import numpy as np
import yaml
import os

logger = logging.getLogger(__name__)


class FactorNormalizer:
    """因子标准化与加权评分器"""

    def __init__(self, config_path: str = None):
        """初始化"""
        if config_path is None:
            config_path = os.path.join(
                os.path.dirname(__file__), 'config', 'factor_config.yaml'
            )

        with open(config_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f)

        self.weights = self.config['weights']
        self.regime_weights = self.config.get('regime_weights', {})

    def normalize_factors(self, factor_data: List[Dict]) -> List[Dict]:
        """
        Z-Score标准化所有因子

        Args:
            factor_data: 包含各股票因子得分的列表

        Returns:
            标准化后的因子数据
        """
        if not factor_data:
            return []

        factor_keys = [
            'technical_score',
            'fundamental_score',
            'capital_score',
            'sentiment_score',
            'sector_score',
            'risk_score',
        ]

        for key in factor_keys:
            values = [d.get(key) for d in factor_data if d.get(key) is not None]
            if len(values) < 2:
                continue

            values = self._winsorize(values)
            mean = float(np.mean(values))
            std = float(np.std(values))

            if std > 0:
                for d in factor_data:
                    raw_value = d.get(key)
                    if raw_value is None:
                        d[f'{key}_normalized'] = None
                    else:
                        clipped_value = self._clip_value(raw_value, values)
                        d[f'{key}_normalized'] = (clipped_value - mean) / std
            else:
                for d in factor_data:
                    if d.get(key) is not None:
                        d[f'{key}_normalized'] = 0.0

        return factor_data

    def calculate_composite_score(
        self,
        factor_data: List[Dict],
        weights_override: Optional[Dict[str, float]] = None,
    ) -> List[Dict]:
        """
        计算综合得分

        Args:
            factor_data: 标准化后的因子数据
            weights_override: 可选的动态权重覆盖

        Returns:
            包含综合得分的因子数据
        """
        weights = weights_override or self.weights

        for d in factor_data:
            composite = 0.0
            weight_sum = 0.0

            for key, weight in weights.items():
                norm_key = f'{key}_normalized'
                value = d.get(norm_key)
                if value is None:
                    continue
                composite += value * weight
                weight_sum += weight

            if weight_sum > 0:
                composite = composite / weight_sum

            raw_score = 50.0 + composite * 10.0
            d['composite_score'] = max(1.0, min(99.0, raw_score))

        return factor_data

    def get_weights_for_regime(self, regime: Optional[str] = None) -> Dict[str, float]:
        """Get configured weights for a market regime."""
        if not regime:
            return self.weights
        return self.regime_weights.get(regime, self.weights)

    @staticmethod
    def _winsorize(values: List[float], lower_q: float = 0.05, upper_q: float = 0.95) -> List[float]:
        if len(values) < 2:
            return values
        lower = np.quantile(values, lower_q)
        upper = np.quantile(values, upper_q)
        return [float(min(max(v, lower), upper)) for v in values]

    @staticmethod
    def _clip_value(value: float, reference_values: List[float]) -> float:
        if not reference_values:
            return float(value)
        lower = min(reference_values)
        upper = max(reference_values)
        return float(min(max(value, lower), upper))
