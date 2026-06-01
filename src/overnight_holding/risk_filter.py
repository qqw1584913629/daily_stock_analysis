# -*- coding: utf-8 -*-
"""
===================================
Risk Filter - 风险过滤器
===================================

对候选股票进行多维度风险检查，包括：
- ST股票过滤
- 连续涨停检查
- 高位风险（乖离率）
- 成交量异常
- 交易时间窗口验证
"""

import logging
from typing import List, Optional
from dataclasses import dataclass
from datetime import datetime, time
import pandas as pd

logger = logging.getLogger(__name__)


@dataclass
class RiskCheckResult:
    """Risk check result"""
    passed: bool
    risk_level: str  # 低/中/高
    risk_factors: List[str]

    def __post_init__(self):
        if self.risk_factors is None:
            self.risk_factors = []


class RiskFilter:
    """
    Risk filter for overnight holding strategy

    Checks:
    1. ST stocks (auto-reject)
    2. Consecutive limit-up days
    3. High deviation from MA (overbought)
    4. Abnormal volume ratio
    5. Trading time window
    """

    def __init__(self, config=None):
        """
        Initialize risk filter

        Args:
            config: Configuration object
        """
        from src.config import get_config
        self.config = config or get_config()

        # Load risk control parameters from config
        self.enabled = getattr(self.config, 'overnight_risk_filter_enabled', True)
        self.max_limit_up_days = getattr(self.config, 'overnight_max_limit_up_days', 2)
        self.max_bias = getattr(self.config, 'overnight_max_bias', 10.0)
        self.max_volume_ratio = getattr(self.config, 'overnight_max_volume_ratio', 10.0)
        self.time_window = getattr(self.config, 'overnight_time_window', '14:30-15:00')

        # Parse time window
        self.window_start, self.window_end = self._parse_time_window(self.time_window)

        logger.info(f"Risk filter initialized: enabled={self.enabled}, "
                    f"max_limit_up={self.max_limit_up_days}, "
                    f"max_bias={self.max_bias}%, "
                    f"max_volume_ratio={self.max_volume_ratio}, "
                    f"time_window={self.time_window}")

    def _parse_time_window(self, window_str: str) -> tuple:
        """
        Parse time window string to time objects

        Args:
            window_str: Time window string, e.g., "14:30-15:00"

        Returns:
            (start_time, end_time) tuple
        """
        try:
            start_str, end_str = window_str.split('-')
            start_hour, start_min = map(int, start_str.strip().split(':'))
            end_hour, end_min = map(int, end_str.strip().split(':'))
            return time(start_hour, start_min), time(end_hour, end_min)
        except Exception as e:
            logger.warning(f"Failed to parse time window '{window_str}': {e}, using default 14:30-15:00")
            return time(14, 30), time(15, 0)

    def check_time_window(self, current_time: Optional[datetime] = None) -> bool:
        """
        Check if current time is within the configured trading window.

        Args:
            current_time: Current time, defaults to now

        Returns:
            True if within window, False otherwise.
        """
        if not self.enabled:
            logger.info("[OK] Risk filter disabled, skipping time window check")
            return True

        now = current_time or datetime.now()
        current_t = now.time()

        if self.start_time <= current_t <= self.end_time:
            logger.info(
                f"[OK] Time window check passed: {current_t.strftime('%H:%M')} "
                f"in [{self.start_time.strftime('%H:%M')}-{self.end_time.strftime('%H:%M')}]"
            )
            return True

        logger.info(
            f"[SKIP] Outside trading window: {current_t.strftime('%H:%M')} "
            f"not in [{self.start_time.strftime('%H:%M')}-{self.end_time.strftime('%H:%M')}]"
        )
        return False

    def check_stock(
        self,
        code: str,
        name: str,
        df: Optional[pd.DataFrame],
        current_price: float,
        volume_ratio: float
    ) -> RiskCheckResult:
        """
        Comprehensive risk check for a single stock

        Args:
            code: Stock code
            name: Stock name
            df: Historical K-line data (at least 5 days)
            current_price: Current price
            volume_ratio: Volume ratio

        Returns:
            RiskCheckResult object
        """
        if not self.enabled:
            return RiskCheckResult(passed=True, risk_level='低', risk_factors=[])

        risk_factors = []
        risk_level = '低'

        # Check 1: ST stocks (auto-reject)
        if self._is_st_stock(name):
            risk_factors.append('ST股票（一票否决）')
            return RiskCheckResult(passed=False, risk_level='高', risk_factors=risk_factors)

        # Check 2: Consecutive limit-up days
        if df is not None and not df.empty:
            limit_up_days = self._check_consecutive_limit_up(df)
            if limit_up_days >= self.max_limit_up_days:
                risk_factors.append(f'连续涨停{limit_up_days}天（高风险）')
                risk_level = '高'

        # Check 3: High deviation from MA5 (overbought)
        if df is not None and not df.empty:
            bias = self._calculate_bias_ma5(df, current_price)
            if bias is not None and bias > self.max_bias:
                risk_factors.append(f'乖离率过高 {bias:.2f}%（高位风险）')
                risk_level = '高'

        # Check 4: Abnormal volume ratio
        if volume_ratio > self.max_volume_ratio:
            risk_factors.append(f'量比异常 {volume_ratio:.2f}（中风险）')
            if risk_level == '低':
                risk_level = '中'

        # Determine pass/fail
        passed = risk_level != '高'

        if passed:
            logger.debug(f"[OK] Risk check passed: {name}({code}), risk_level={risk_level}")
        else:
            logger.info(f"[FAIL] Risk check failed: {name}({code}), factors={risk_factors}")

        return RiskCheckResult(passed=passed, risk_level=risk_level, risk_factors=risk_factors)

    def _is_st_stock(self, name: str) -> bool:
        """
        Check if stock is ST/ST*

        Args:
            name: Stock name

        Returns:
            True if ST stock
        """
        return 'ST' in name.upper() or 'st' in name

    def _check_consecutive_limit_up(self, df: pd.DataFrame, lookback: int = 5) -> int:
        """
        Check consecutive limit-up days in recent period

        Args:
            df: K-line data
            lookback: Lookback period (days)

        Returns:
            Number of consecutive limit-up days
        """
        if df is None or len(df) < 2:
            return 0

        # Get recent data
        recent_df = df.tail(lookback)

        # Calculate daily change percentage
        recent_df = recent_df.copy()
        recent_df['change_pct'] = recent_df['close'].pct_change() * 100

        # Check consecutive limit-up (>9.5% as threshold)
        consecutive_count = 0
        for change in reversed(recent_df['change_pct'].tolist()):
            if pd.notna(change) and change >= 9.5:
                consecutive_count += 1
            else:
                break

        return consecutive_count

    def _calculate_bias_ma5(self, df: pd.DataFrame, current_price: float) -> Optional[float]:
        """
        Calculate deviation from MA5

        Args:
            df: K-line data
            current_price: Current price

        Returns:
            Bias percentage, None if calculation fails
        """
        if df is None or len(df) < 5:
            return None

        try:
            # Calculate MA5
            ma5 = df['close'].tail(5).mean()

            if ma5 <= 0:
                return None

            # Calculate bias: (current_price - ma5) / ma5 * 100
            bias = (current_price - ma5) / ma5 * 100

            return bias

        except Exception as e:
            logger.debug(f"Failed to calculate bias: {e}")
            return None


if __name__ == "__main__":
    # Test code
    import sys
    import os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

    from src.logging_config import setup_logging
    setup_logging(log_prefix="risk_filter_test", debug=True)

    # Test time window check
    risk_filter = RiskFilter()
    print("\n=== Time Window Check ===")
    print(f"Current time: {datetime.now().strftime('%H:%M')}")
    print(f"Time window: {risk_filter.time_window}")
    print(f"Check result: {risk_filter.check_time_window()}")

    # Test stock risk check
    print("\n=== Stock Risk Check ===")

    # Mock data
    test_df = pd.DataFrame({
        'close': [10.0, 10.5, 11.0, 11.5, 12.0, 12.5]
    })

    # Test 1: Normal stock
    result = risk_filter.check_stock('600519', '贵州茅台', test_df, 12.5, 1.5)
    print(f"\nTest 1 - Normal stock:")
    print(f"  Passed: {result.passed}")
    print(f"  Risk level: {result.risk_level}")
    print(f"  Risk factors: {result.risk_factors}")

    # Test 2: ST stock
    result = risk_filter.check_stock('600000', 'ST测试', test_df, 12.5, 1.5)
    print(f"\nTest 2 - ST stock:")
    print(f"  Passed: {result.passed}")
    print(f"  Risk level: {result.risk_level}")
    print(f"  Risk factors: {result.risk_factors}")

    # Test 3: High volume ratio
    result = risk_filter.check_stock('600519', '贵州茅台', test_df, 12.5, 15.0)
    print(f"\nTest 3 - High volume ratio:")
    print(f"  Passed: {result.passed}")
    print(f"  Risk level: {result.risk_level}")
    print(f"  Risk factors: {result.risk_factors}")

    # Test 4: High bias
    result = risk_filter.check_stock('600519', '贵州茅台', test_df, 15.0, 1.5)
    print(f"\nTest 4 - High bias:")
    print(f"  Passed: {result.passed}")
    print(f"  Risk level: {result.risk_level}")
    print(f"  Risk factors: {result.risk_factors}")
