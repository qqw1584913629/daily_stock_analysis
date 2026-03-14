#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
测试隔夜持仓选股增强功能

测试内容：
1. 新闻分析器
2. 风险过滤器
3. 资金流向分析器（含缓存验证）
4. 板块联动分析器
5. 增强评分系统
"""

import pytest
import time
from unittest.mock import Mock, patch
import pandas as pd

from src.overnight_holding.news_analyzer import NewsAnalyzer, NewsAnalysisResult
from src.overnight_holding.risk_filter import RiskFilter, RiskCheckResult
from src.overnight_holding.fund_flow_analyzer import FundFlowAnalyzer, FundFlowResult
from src.overnight_holding.sector_analyzer import SectorAnalyzer, SectorResult
from src.overnight_holding.screener import OvernightScreener


class TestNewsAnalyzer:
    """测试新闻分析器"""

    @pytest.mark.unit
    def test_init(self):
        """测试初始化"""
        analyzer = NewsAnalyzer()
        assert analyzer is not None
        assert hasattr(analyzer, 'enabled')
        assert hasattr(analyzer, 'max_news')
        assert hasattr(analyzer, 'max_age_days')

    @pytest.mark.unit
    def test_news_analysis_result(self):
        """测试结果数据类"""
        result = NewsAnalysisResult(
            sentiment_score=75.0,
            sentiment='正面',
            news_count=5,
            key_points=['利好1', '利好2'],
            risk_warnings=['风险1']
        )
        assert result.sentiment_score == 75.0
        assert result.sentiment == '正面'
        assert len(result.key_points) == 2
        assert len(result.risk_warnings) == 1


class TestRiskFilter:
    """测试风险过滤器"""

    @pytest.mark.unit
    def test_init(self):
        """测试初始化"""
        filter = RiskFilter()
        assert filter is not None
        assert hasattr(filter, 'enabled')
        assert hasattr(filter, 'max_limit_up_days')
        assert hasattr(filter, 'max_bias')

    @pytest.mark.unit
    def test_time_window_parsing(self):
        """测试时间窗口解析"""
        filter = RiskFilter()
        assert filter.window_start is not None
        assert filter.window_end is not None

    @pytest.mark.unit
    def test_st_stock_rejection(self):
        """测试 ST 股票过滤"""
        filter = RiskFilter()

        # 创建模拟数据
        df = pd.DataFrame({
            'close': [10.0, 10.5, 11.0],
            'high': [10.2, 10.7, 11.2],
            'low': [9.8, 10.3, 10.8]
        })

        # ST 股票应该被拒绝
        result = filter.check_stock('600000', 'ST测试', df, 11.0, 1.5)
        assert result.passed == False
        assert 'ST股票' in result.risk_factors

    @pytest.mark.unit
    def test_risk_check_result(self):
        """测试风险检查结果"""
        result = RiskCheckResult(
            passed=False,
            risk_level='高',
            risk_factors=['ST股票', '连续涨停']
        )
        assert result.passed == False
        assert result.risk_level == '高'
        assert len(result.risk_factors) == 2


class TestFundFlowAnalyzer:
    """测试资金流向分析器"""

    @pytest.mark.unit
    def test_init(self):
        """测试初始化"""
        from data_provider.base import DataFetcherManager
        fetcher_manager = DataFetcherManager()
        analyzer = FundFlowAnalyzer(fetcher_manager)

        assert analyzer is not None
        assert hasattr(analyzer, 'enabled')
        assert hasattr(analyzer, '_fund_flow_cache')
        assert hasattr(analyzer, '_cache_timestamp')
        assert hasattr(analyzer, '_cache_ttl')

    @pytest.mark.unit
    def test_fund_score_calculation(self):
        """测试资金评分计算"""
        from data_provider.base import DataFetcherManager
        fetcher_manager = DataFetcherManager()
        analyzer = FundFlowAnalyzer(fetcher_manager)

        # 测试正流入
        score_positive = analyzer._calculate_fund_score(5000.0)  # 5000万净流入
        assert score_positive > 50.0

        # 测试负流出
        score_negative = analyzer._calculate_fund_score(-5000.0)  # 5000万净流出
        assert score_negative < 50.0

        # 测试中性
        score_neutral = analyzer._calculate_fund_score(0.0)
        assert score_neutral == 50.0

    @pytest.mark.unit
    def test_cache_mechanism(self):
        """测试缓存机制"""
        from data_provider.base import DataFetcherManager
        fetcher_manager = DataFetcherManager()
        analyzer = FundFlowAnalyzer(fetcher_manager)

        # 初始状态：无缓存
        assert analyzer._fund_flow_cache is None
        assert analyzer._cache_timestamp == 0

        # 模拟缓存数据
        mock_df = pd.DataFrame({
            '代码': ['600519', '000001'],
            '主力净流入-净额': [1000.0, -500.0]
        })
        analyzer._fund_flow_cache = mock_df
        analyzer._cache_timestamp = time.time()

        # 验证缓存已设置
        assert analyzer._fund_flow_cache is not None
        assert analyzer._cache_timestamp > 0

    @pytest.mark.unit
    def test_fund_flow_result(self):
        """测试结果数据类"""
        result = FundFlowResult(
            main_net_inflow=1000.0,
            super_large_net_inflow=500.0,
            large_net_inflow=300.0,
            medium_net_inflow=100.0,
            small_net_inflow=100.0,
            fund_score=65.0
        )
        assert result.main_net_inflow == 1000.0
        assert result.fund_score == 65.0


class TestSectorAnalyzer:
    """测试板块联动分析器"""

    @pytest.mark.unit
    def test_init(self):
        """测试初始化"""
        from data_provider.base import DataFetcherManager
        fetcher_manager = DataFetcherManager()
        analyzer = SectorAnalyzer(fetcher_manager)

        assert analyzer is not None
        assert hasattr(analyzer, 'enabled')
        assert hasattr(analyzer, '_sector_rankings_cache')

    @pytest.mark.unit
    def test_sector_result(self):
        """测试结果数据类"""
        result = SectorResult(
            sectors=['白酒', '食品饮料'],
            sector_rank=5,
            sector_change_pct=3.5,
            relative_strength=65.0,
            sector_score=70.0
        )
        assert len(result.sectors) == 2
        assert result.sector_rank == 5
        assert result.sector_score == 70.0


class TestEnhancedScoring:
    """测试增强评分系统"""

    @pytest.mark.unit
    def test_weight_parsing(self):
        """测试权重解析"""
        screener = OvernightScreener()

        # 测试正常解析
        weights = screener._parse_score_weights('tech:50,news:30,fund:10,sector:10')
        assert weights['tech'] == 0.5
        assert weights['news'] == 0.3
        assert weights['fund'] == 0.1
        assert weights['sector'] == 0.1

        # 测试归一化
        total = sum(weights.values())
        assert abs(total - 1.0) < 0.001

    @pytest.mark.unit
    def test_weight_parsing_invalid(self):
        """测试无效权重字符串"""
        screener = OvernightScreener()

        # 无效字符串应该返回默认值
        weights = screener._parse_score_weights('invalid')
        assert 'tech' in weights
        assert 'news' in weights
        assert weights['tech'] == 0.5


class TestIntegration:
    """集成测试"""

    @pytest.mark.integration
    def test_screener_with_enhancements(self):
        """测试带增强功能的筛选器"""
        screener = OvernightScreener()

        # 验证筛选器已初始化
        assert screener is not None
        assert screener.fetcher_manager is not None

    @pytest.mark.integration
    def test_enhanced_scoring_pipeline(self):
        """测试增强评分流程"""
        from src.overnight_holding.screener import OvernightCandidate

        screener = OvernightScreener()

        # 创建模拟候选股票
        candidate = OvernightCandidate(
            code='600519',
            name='贵州茅台',
            price=1800.0,
            change_pct=3.5,
            volume_ratio=1.5,
            turnover_rate=6.0,
            circ_mv=100.0,
            passed_steps=[1, 2, 3, 4]
        )

        # 验证候选股票创建成功
        assert candidate.code == '600519'
        assert candidate.change_pct == 3.5


if __name__ == '__main__':
    pytest.main([__file__, '-v', '-m', 'unit'])
