# -*- coding: utf-8 -*-
"""
测试基本面数据获取
"""
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.config import setup_env
setup_env()

from src.quantitative.data_fetcher import QuantDataFetcher

# 测试
fetcher = QuantDataFetcher()

test_codes = ['600519', '000001', '002897']

for code in test_codes:
    print(f'\n测试股票: {code}')
    data = fetcher.get_fundamental_data(code)
    if data:
        print(f'  ROE: {data.get("roe", 0):.2f}%')
        print(f'  营收增长: {data.get("revenue_growth", 0):.2f}%')
        print(f'  利润增长: {data.get("profit_growth", 0):.2f}%')
        print(f'  负债率: {data.get("debt_ratio", 0):.2f}%')
    else:
        print('  获取失败')
