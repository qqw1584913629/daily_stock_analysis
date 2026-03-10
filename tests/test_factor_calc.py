# -*- coding: utf-8 -*-
"""
测试因子计算
"""
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.config import setup_env
setup_env()

import logging
from src.quantitative.factor_calculator import FactorCalculator
from data_provider.base import DataFetcherManager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 测试单只股票
code = "600519"
logger.info(f"测试股票: {code}")

# 获取数据
fetcher = DataFetcherManager()
df = fetcher.get_daily_data(code, days=60)

logger.info(f"返回数据类型: {type(df)}")
logger.info(f"数据是否为None: {df is None}")
if df is not None:
    logger.info(f"数据长度: {len(df)}")
    logger.info(f"数据列: {df.columns.tolist() if hasattr(df, 'columns') else 'N/A'}")

if df is not None and len(df) >= 20:
    logger.info(f"数据获取成功: {len(df)} 行")

    # 计算技术因子
    calculator = FactorCalculator()
    score = calculator.calculate_technical_score(code, df)
    logger.info(f"技术得分: {score}")

    # 计算基本面因子
    fund_score = calculator.calculate_fundamental_score(code)
    logger.info(f"基本面得分: {fund_score}")

    # 计算资金流因子
    cap_score = calculator.calculate_capital_score(code)
    logger.info(f"资金流得分: {cap_score}")
else:
    logger.error("数据获取失败")
