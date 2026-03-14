# -*- coding: utf-8 -*-
"""
===================================
Fund Flow Analyzer - 资金流向分析器
===================================

分析股票的主力资金流向，包括：
- 主力净流入/流出
- 超大单、大单、中单、小单资金流向
- 资金流向评分（0-100）
"""

import logging
import time
from typing import Optional, Dict, Any
from dataclasses import dataclass
import pandas as pd

logger = logging.getLogger(__name__)


@dataclass
class FundFlowResult:
    """Fund flow analysis result"""
    main_net_inflow: float  # 主力净流入（万元）
    super_large_net_inflow: float  # 超大单净流入（万元）
    large_net_inflow: float  # 大单净流入（万元）
    medium_net_inflow: float  # 中单净流入（万元）
    small_net_inflow: float  # 小单净流入（万元）
    fund_score: float  # 资金流向评分（0-100）

    def __post_init__(self):
        # Ensure all values are float
        self.main_net_inflow = float(self.main_net_inflow or 0)
        self.super_large_net_inflow = float(self.super_large_net_inflow or 0)
        self.large_net_inflow = float(self.large_net_inflow or 0)
        self.medium_net_inflow = float(self.medium_net_inflow or 0)
        self.small_net_inflow = float(self.small_net_inflow or 0)
        self.fund_score = float(self.fund_score or 50.0)


class FundFlowAnalyzer:
    """
    Fund flow analyzer for overnight holding strategy

    Features:
    1. Fetch main fund flow data (super large, large, medium, small orders)
    2. Calculate fund flow score based on net inflow
    3. Support multiple data sources (AkShare, Tushare)
    """

    def __init__(self, fetcher_manager, config=None):
        """
        Initialize fund flow analyzer

        Args:
            fetcher_manager: DataFetcherManager instance
            config: Configuration object
        """
        from src.config import get_config
        self.fetcher_manager = fetcher_manager
        self.config = config or get_config()

        # Load fund flow parameters
        self.enabled = getattr(self.config, 'overnight_fund_flow_enabled', True)

        # Cache for full market fund flow data (avoid redundant API calls)
        self._fund_flow_cache: Optional[pd.DataFrame] = None
        self._cache_timestamp: float = 0
        self._cache_ttl: int = 3600  # 1 hour TTL

        logger.info(f"Fund flow analyzer initialized: enabled={self.enabled}")

    def analyze(self, code: str) -> Optional[FundFlowResult]:
        """
        Analyze fund flow for a stock

        Args:
            code: Stock code

        Returns:
            FundFlowResult or None if analysis fails
        """
        if not self.enabled:
            logger.debug("Fund flow analysis disabled")
            return None

        try:
            # Try to get fund flow data from AkShare
            fund_data = self._fetch_fund_flow_akshare(code)

            if fund_data is None:
                logger.debug(f"No fund flow data for {code}")
                return None

            # Calculate fund score
            fund_score = self._calculate_fund_score(fund_data['main_net_inflow'])

            result = FundFlowResult(
                main_net_inflow=fund_data['main_net_inflow'],
                super_large_net_inflow=fund_data.get('super_large_net_inflow', 0),
                large_net_inflow=fund_data.get('large_net_inflow', 0),
                medium_net_inflow=fund_data.get('medium_net_inflow', 0),
                small_net_inflow=fund_data.get('small_net_inflow', 0),
                fund_score=fund_score
            )

            logger.debug(f"Fund flow analysis completed: {code}, "
                        f"main_inflow={result.main_net_inflow:.2f}万, "
                        f"score={result.fund_score:.1f}")

            return result

        except Exception as e:
            logger.debug(f"Fund flow analysis failed for {code}: {e}")
            return None

    def _fetch_fund_flow_akshare(self, code: str) -> Optional[Dict[str, float]]:
        """
        Fetch fund flow data from AkShare (with caching)

        Args:
            code: Stock code

        Returns:
            Dict with fund flow data or None
        """
        try:
            import akshare as ak

            # Check if cache is valid
            current_time = time.time()
            if self._fund_flow_cache is not None and (current_time - self._cache_timestamp) < self._cache_ttl:
                df = self._fund_flow_cache
                logger.debug(f"Using cached fund flow data (age: {current_time - self._cache_timestamp:.0f}s)")
            else:
                # Fetch full market data once
                logger.info("Fetching full market fund flow data from AkShare...")
                df = ak.stock_individual_fund_flow_rank(indicator="今日")

                if df is None or df.empty:
                    return None

                # Cache the result
                self._fund_flow_cache = df
                self._cache_timestamp = current_time
                logger.info(f"Cached fund flow data for {len(df)} stocks")

            # Find the stock by code
            # AkShare returns code without prefix (e.g., "600519" not "sh600519")
            clean_code = code.replace('sh', '').replace('sz', '').replace('bj', '')

            stock_data = df[df['代码'] == clean_code]

            if stock_data.empty:
                return None

            row = stock_data.iloc[0]

            # Extract fund flow data (unit: 万元)
            # Note: Column names may have "今日" prefix
            return {
                'main_net_inflow': float(row.get('今日主力净流入-净额', row.get('主力净流入-净额', 0))),
                'super_large_net_inflow': float(row.get('今日超大单净流入-净额', row.get('超大单净流入-净额', 0))),
                'large_net_inflow': float(row.get('今日大单净流入-净额', row.get('大单净流入-净额', 0))),
                'medium_net_inflow': float(row.get('今日中单净流入-净额', row.get('中单净流入-净额', 0))),
                'small_net_inflow': float(row.get('今日小单净流入-净额', row.get('小单净流入-净额', 0))),
            }

        except Exception as e:
            logger.debug(f"Failed to fetch fund flow from AkShare for {code}: {e}")
            return None

    def _calculate_fund_score(self, main_net_inflow: float) -> float:
        """
        Calculate fund flow score based on main net inflow

        Scoring logic:
        - Base score: 50
        - Net inflow > 0: +5 per 1000万, max +50
        - Net outflow < 0: -5 per 1000万, max -50
        - Final range: [0, 100]

        Args:
            main_net_inflow: Main net inflow (万元)

        Returns:
            Fund score (0-100)
        """
        base_score = 50.0

        # Calculate score adjustment (per 1000万)
        adjustment = (main_net_inflow / 1000.0) * 5.0

        # Apply limits
        adjustment = max(-50.0, min(50.0, adjustment))

        final_score = base_score + adjustment

        # Ensure range [0, 100]
        final_score = max(0.0, min(100.0, final_score))

        return round(final_score, 2)


if __name__ == "__main__":
    # Test code
    import sys
    import os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

    from src.logging_config import setup_logging
    from data_provider.base import DataFetcherManager

    setup_logging(log_prefix="fund_flow_test", debug=True)

    print("\n=== Fund Flow Analyzer Test ===")

    fetcher_manager = DataFetcherManager()
    analyzer = FundFlowAnalyzer(fetcher_manager)

    print(f"Enabled: {analyzer.enabled}")

    if analyzer.enabled:
        # Test with a real stock
        test_codes = ['600519', '000001', '600036']

        for code in test_codes:
            print(f"\n[Test] {code}")
            result = analyzer.analyze(code)

            if result:
                print(f"  Main net inflow: {result.main_net_inflow:.2f} 万元")
                print(f"  Super large: {result.super_large_net_inflow:.2f} 万元")
                print(f"  Large: {result.large_net_inflow:.2f} 万元")
                print(f"  Fund score: {result.fund_score:.1f}")
            else:
                print(f"  No data available")
    else:
        print("Fund flow analysis disabled")
