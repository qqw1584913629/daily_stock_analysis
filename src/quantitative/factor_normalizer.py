# -*- coding: utf-8 -*-
"""
因子标准化与加权评分模块
"""

import logging
from typing import Dict, List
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

        # 收集所有因子的原始值
        factor_keys = ['technical_score', 'fundamental_score', 'capital_score', 'sentiment_score']

        for key in factor_keys:
            values = [d.get(key, 0) for d in factor_data]
            if not values or all(v == 0 for v in values):
                continue

            # Z-Score标准化
            mean = np.mean(values)
            std = np.std(values)

            if std > 0:
                for d in factor_data:
                    raw_value = d.get(key, 0)
                    d[f'{key}_normalized'] = (raw_value - mean) / std
            else:
                for d in factor_data:
                    d[f'{key}_normalized'] = 0

        return factor_data

    def calculate_composite_score(self, factor_data: List[Dict]) -> List[Dict]:
        """
        计算综合得分

        Args:
            factor_data: 标准化后的因子数据

        Returns:
            包含综合得分的因子数据
        """
        for d in factor_data:
            # 加权求和（标准化后的值）
            composite = 0
            composite += d.get('technical_score_normalized', 0) * self.weights['technical']
            composite += d.get('fundamental_score_normalized', 0) * self.weights['fundamental']
            composite += d.get('capital_score_normalized', 0) * self.weights['capital']
            composite += d.get('sentiment_score_normalized', 0) * self.weights['sentiment']

            # 转换为0-100分制（映射到正态分布）
            d['composite_score'] = max(0, min(100, 50 + composite * 15))

        return factor_data
