# -*- coding: utf-8 -*-
"""
数据获取扩展模块 - 基本面和资金流数据
"""

import logging
from typing import Dict, Optional
import akshare as ak
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


class QuantDataFetcher:
    """量化数据获取器"""

    def __init__(self):
        self._cache = {}
        self._cache_time = {}

    def get_fundamental_data(self, code: str) -> Dict:
        """
        获取基本面数据

        Args:
            code: 股票代码（如 '600519'）

        Returns:
            基本面数据字典
        """
        cache_key = f'fundamental_{code}'

        # 检查缓存（基本面数据缓存1天）
        if cache_key in self._cache:
            cache_age = (datetime.now() - self._cache_time[cache_key]).total_seconds()
            if cache_age < 86400:  # 24小时
                return self._cache[cache_key]

        try:
            # 使用 stock_financial_abstract 获取财务摘要
            df = ak.stock_financial_abstract(symbol=code)
            if df is None or df.empty:
                return {}

            # 获取最新一期数据（最新的列）
            latest_col = df.columns[2]  # 第3列是最新财报期

            # 提取需要的指标
            data = {}

            # ROE - 净资产收益率
            roe_row = df[df['指标'] == '净资产收益率(ROE)']
            if not roe_row.empty:
                data['roe'] = float(roe_row[latest_col].values[0] or 0)

            # 营业总收入同比增长 - 需要计算
            revenue_row = df[df['指标'] == '营业总收入']
            if not revenue_row.empty and len(df.columns) > 6:
                current = float(revenue_row[latest_col].values[0] or 0)
                previous = float(revenue_row[df.columns[6]].values[0] or 0)  # 去年同期
                if previous > 0:
                    data['revenue_growth'] = ((current - previous) / previous) * 100

            # 净利润同比增长 - 需要计算
            profit_row = df[df['指标'] == '净利润']
            if not profit_row.empty and len(df.columns) > 6:
                current = float(profit_row[latest_col].values[0] or 0)
                previous = float(profit_row[df.columns[6]].values[0] or 0)
                if previous > 0:
                    data['profit_growth'] = ((current - previous) / previous) * 100

            # 资产负债率
            debt_row = df[df['指标'] == '资产负债率']
            if not debt_row.empty:
                data['debt_ratio'] = float(debt_row[latest_col].values[0] or 0)

            # 设置默认值
            data.setdefault('roe', 0)
            data.setdefault('revenue_growth', 0)
            data.setdefault('profit_growth', 0)
            data.setdefault('debt_ratio', 0)
            data.setdefault('current_ratio', 0)

            self._cache[cache_key] = data
            self._cache_time[cache_key] = datetime.now()

            return data

        except Exception as e:
            logger.debug(f"获取{code}基本面数据失败: {e}")
            return {}

    def get_capital_flow_data(self, code: str) -> Dict:
        """
        获取资金流向数据

        Args:
            code: 股票代码（如 '600519'）

        Returns:
            资金流向数据字典
        """
        cache_key = f'capital_{code}'

        # 检查缓存（资金流数据缓存10分钟）
        if cache_key in self._cache:
            cache_age = (datetime.now() - self._cache_time[cache_key]).total_seconds()
            if cache_age < 600:  # 10分钟
                return self._cache[cache_key]

        try:
            # 获取个股资金流
            df = ak.stock_individual_fund_flow(stock=code, market="sh" if code.startswith('6') else "sz")
            if df is None or df.empty:
                return {}

            # 计算近5日主力资金净流入
            recent_5d = df.tail(5)
            main_inflow = recent_5d['主力净流入-净额'].sum() if '主力净流入-净额' in recent_5d.columns else 0

            data = {
                'main_inflow_5d': float(main_inflow),
                'main_inflow_ratio': float(recent_5d['主力净流入-净占比'].mean() if '主力净流入-净占比' in recent_5d.columns else 0),
            }

            self._cache[cache_key] = data
            self._cache_time[cache_key] = datetime.now()

            return data

        except Exception as e:
            logger.debug(f"获取{code}资金流数据失败: {e}")
            return {}
