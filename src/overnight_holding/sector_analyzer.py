# -*- coding: utf-8 -*-
"""
===================================
Sector Analyzer - 板块联动分析器
===================================

分析股票所属板块的表现和相对强度，包括：
- 股票所属板块识别
- 板块涨幅排名
- 相对强度计算（股票涨幅 vs 板块涨幅）
- 板块评分（0-100）
"""

import logging
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
import pandas as pd
import time

logger = logging.getLogger(__name__)


@dataclass
class SectorResult:
    """Sector analysis result"""
    sectors: List[str]  # 所属板块列表
    sector_rank: int  # 板块排名（1=最强）
    sector_change_pct: float  # 板块涨跌幅
    relative_strength: float  # 相对强度（0-100）
    sector_score: float  # 板块评分（0-100）

    def __post_init__(self):
        if self.sectors is None:
            self.sectors = []
        self.sector_rank = int(self.sector_rank or 0)
        self.sector_change_pct = float(self.sector_change_pct or 0)
        self.relative_strength = float(self.relative_strength or 50.0)
        self.sector_score = float(self.sector_score or 50.0)


class SectorAnalyzer:
    """
    Sector analyzer for overnight holding strategy

    Features:
    1. Identify stock's sectors
    2. Get sector ranking by performance
    3. Calculate relative strength (stock vs sector)
    4. Calculate sector score
    """

    def __init__(self, fetcher_manager, config=None):
        """
        Initialize sector analyzer

        Args:
            fetcher_manager: DataFetcherManager instance
            config: Configuration object
        """
        from src.config import get_config
        self.fetcher_manager = fetcher_manager
        self.config = config or get_config()

        # Load sector analysis parameters
        self.enabled = getattr(self.config, 'overnight_sector_enabled', True)

        # Cache for sector rankings (valid for current session)
        self._sector_rankings_cache: Optional[pd.DataFrame] = None
        self._cache_timestamp: float = 0
        self._cache_ttl: int = 3600  # 1 hour

        logger.info(f"Sector analyzer initialized: enabled={self.enabled}")

    def analyze(self, code: str, stock_change_pct: float) -> Optional[SectorResult]:
        """
        Analyze sector performance for a stock

        Args:
            code: Stock code
            stock_change_pct: Stock's change percentage

        Returns:
            SectorResult or None if analysis fails
        """
        if not self.enabled:
            logger.debug("Sector analysis disabled")
            return None

        try:
            # Step 1: Get stock's sectors
            sectors = self._get_stock_sectors(code)

            if not sectors:
                logger.debug(f"No sector data for {code}")
                return None

            # Step 2: Get sector rankings
            sector_rankings = self._get_sector_rankings()

            if sector_rankings is None or sector_rankings.empty:
                logger.debug("No sector rankings available")
                return None

            # Step 3: Find best sector (highest ranking)
            best_sector = None
            best_rank = float('inf')
            best_change_pct = 0.0

            for sector in sectors:
                sector_data = sector_rankings[sector_rankings['板块名称'] == sector]
                if not sector_data.empty:
                    rank = len(sector_rankings) - sector_data.index[0]  # Higher index = better rank
                    change_pct = float(sector_data.iloc[0].get('涨跌幅', 0))

                    if rank < best_rank:
                        best_rank = rank
                        best_sector = sector
                        best_change_pct = change_pct

            if best_sector is None:
                logger.debug(f"No matching sector found for {code}")
                return None

            # Step 4: Calculate relative strength
            relative_strength = self._calculate_relative_strength(
                stock_change_pct, best_change_pct
            )

            # Step 5: Calculate sector score
            sector_score = self._calculate_sector_score(
                best_rank, len(sector_rankings), relative_strength
            )

            result = SectorResult(
                sectors=sectors,
                sector_rank=best_rank,
                sector_change_pct=best_change_pct,
                relative_strength=relative_strength,
                sector_score=sector_score
            )

            logger.debug(f"Sector analysis completed: {code}, "
                        f"sector={best_sector}, rank={best_rank}, "
                        f"score={sector_score:.1f}")

            return result

        except Exception as e:
            logger.debug(f"Sector analysis failed for {code}: {e}")
            return None

    def _get_stock_sectors(self, code: str) -> List[str]:
        """
        Get stock's sectors from AkShare

        Args:
            code: Stock code

        Returns:
            List of sector names
        """
        try:
            import akshare as ak

            # Get stock's industry classification
            # AkShare API: stock_board_industry_name_em
            clean_code = code.replace('sh', '').replace('sz', '').replace('bj', '')

            df = ak.stock_board_industry_name_em(symbol=clean_code)

            if df is None or df.empty:
                return []

            # Extract sector names
            sectors = df['板块名称'].tolist()

            return sectors

        except Exception as e:
            logger.debug(f"Failed to get sectors for {code}: {e}")
            return []

    def _get_sector_rankings(self) -> Optional[pd.DataFrame]:
        """
        Get sector rankings by performance (cached)

        Returns:
            DataFrame with sector rankings or None
        """
        # Check cache
        current_time = time.time()
        if (self._sector_rankings_cache is not None and
            current_time - self._cache_timestamp < self._cache_ttl):
            return self._sector_rankings_cache

        try:
            import akshare as ak

            # Get sector summary (sorted by performance)
            # AkShare API: stock_board_industry_summary_ths
            df = ak.stock_board_industry_summary_ths()

            if df is None or df.empty:
                return None

            # Sort by change percentage (descending)
            df = df.sort_values(by='涨跌幅', ascending=False).reset_index(drop=True)

            # Cache result
            self._sector_rankings_cache = df
            self._cache_timestamp = current_time

            logger.debug(f"Sector rankings cached: {len(df)} sectors")

            return df

        except Exception as e:
            logger.debug(f"Failed to get sector rankings: {e}")
            return None

    def _calculate_relative_strength(
        self,
        stock_change_pct: float,
        sector_change_pct: float
    ) -> float:
        """
        Calculate relative strength of stock vs sector

        Formula: 50 + (stock_change - sector_change) * 10
        Range: [0, 100]

        Args:
            stock_change_pct: Stock's change percentage
            sector_change_pct: Sector's change percentage

        Returns:
            Relative strength score (0-100)
        """
        base_score = 50.0

        # Calculate difference
        diff = stock_change_pct - sector_change_pct

        # Amplify difference (10x)
        adjustment = diff * 10.0

        # Apply limits
        adjustment = max(-50.0, min(50.0, adjustment))

        final_score = base_score + adjustment

        # Ensure range [0, 100]
        final_score = max(0.0, min(100.0, final_score))

        return round(final_score, 2)

    def _calculate_sector_score(
        self,
        sector_rank: int,
        total_sectors: int,
        relative_strength: float
    ) -> float:
        """
        Calculate sector score

        Formula: rank_score * 0.6 + relative_strength * 0.4

        Args:
            sector_rank: Sector rank (1=best)
            total_sectors: Total number of sectors
            relative_strength: Relative strength score (0-100)

        Returns:
            Sector score (0-100)
        """
        # Calculate rank score (1=100, last=0)
        rank_score = (1 - (sector_rank - 1) / max(total_sectors - 1, 1)) * 100

        # Weighted combination
        sector_score = rank_score * 0.6 + relative_strength * 0.4

        return round(sector_score, 2)


if __name__ == "__main__":
    # Test code
    import sys
    import os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

    from src.logging_config import setup_logging
    from data_provider.base import DataFetcherManager

    setup_logging(log_prefix="sector_test", debug=True)

    print("\n=== Sector Analyzer Test ===")

    fetcher_manager = DataFetcherManager()
    analyzer = SectorAnalyzer(fetcher_manager)

    print(f"Enabled: {analyzer.enabled}")

    if analyzer.enabled:
        # Test with real stocks
        test_cases = [
            ('600519', 3.5),  # 贵州茅台, 涨3.5%
            ('000001', 2.0),  # 平安银行, 涨2.0%
            ('600036', -1.5), # 招商银行, 跌1.5%
        ]

        for code, change_pct in test_cases:
            print(f"\n[Test] {code} (涨跌幅: {change_pct}%)")
            result = analyzer.analyze(code, change_pct)

            if result:
                print(f"  Sectors: {', '.join(result.sectors[:3])}")
                print(f"  Best sector rank: {result.sector_rank}")
                print(f"  Sector change: {result.sector_change_pct:.2f}%")
                print(f"  Relative strength: {result.relative_strength:.1f}")
                print(f"  Sector score: {result.sector_score:.1f}")
            else:
                print(f"  No data available")
    else:
        print("Sector analysis disabled")
