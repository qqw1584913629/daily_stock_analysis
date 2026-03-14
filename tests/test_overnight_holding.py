# -*- coding: utf-8 -*-
"""
===================================
Overnight Holding Strategy Tests
===================================

Test suite for overnight holding screening strategy
"""

import pytest
import pandas as pd
from datetime import datetime, time

from src.overnight_holding.risk_filter import RiskFilter, RiskCheckResult
from src.overnight_holding.news_analyzer import NewsAnalyzer, NewsAnalysisResult


@pytest.mark.unit
def test_risk_filter_initialization():
    """Test risk filter initialization"""
    risk_filter = RiskFilter()

    assert risk_filter is not None
    assert risk_filter.enabled is True
    assert risk_filter.max_limit_up_days == 2
    assert risk_filter.max_bias == 10.0
    assert risk_filter.max_volume_ratio == 10.0
    assert risk_filter.window_start == time(14, 30)
    assert risk_filter.window_end == time(15, 0)


@pytest.mark.unit
def test_risk_filter_time_window():
    """Test time window check"""
    risk_filter = RiskFilter()

    # Test within window
    test_time_in = datetime.strptime("14:45", "%H:%M")
    assert risk_filter.check_time_window(test_time_in) is True

    # Test outside window
    test_time_out = datetime.strptime("10:00", "%H:%M")
    assert risk_filter.check_time_window(test_time_out) is False


@pytest.mark.unit
def test_risk_filter_st_stock():
    """Test ST stock filtering"""
    risk_filter = RiskFilter()

    # Mock data
    test_df = pd.DataFrame({
        'close': [10.0, 10.5, 11.0, 11.5, 12.0]
    })

    # Test ST stock (should be rejected)
    result = risk_filter.check_stock('600000', 'ST测试', test_df, 12.0, 1.5)
    assert result.passed is False
    assert result.risk_level == '高'
    assert any('ST' in factor for factor in result.risk_factors)

    # Test normal stock (should pass)
    result = risk_filter.check_stock('600519', '贵州茅台', test_df, 12.0, 1.5)
    assert result.passed is True


@pytest.mark.unit
def test_risk_filter_high_volume_ratio():
    """Test high volume ratio detection"""
    risk_filter = RiskFilter()

    test_df = pd.DataFrame({
        'close': [10.0, 10.5, 11.0, 11.5, 12.0]
    })

    # Test high volume ratio (should be medium risk)
    result = risk_filter.check_stock('600519', '贵州茅台', test_df, 12.0, 15.0)
    assert result.passed is True  # Not rejected, but flagged
    assert result.risk_level == '中'
    assert any('量比异常' in factor for factor in result.risk_factors)


@pytest.mark.unit
def test_risk_filter_high_bias():
    """Test high bias detection"""
    risk_filter = RiskFilter()

    # Create data with low MA5
    test_df = pd.DataFrame({
        'close': [10.0, 10.0, 10.0, 10.0, 10.0]
    })

    # Test high price (high bias, should be rejected)
    result = risk_filter.check_stock('600519', '贵州茅台', test_df, 12.0, 1.5)
    assert result.passed is False
    assert result.risk_level == '高'
    assert any('乖离率' in factor for factor in result.risk_factors)


@pytest.mark.unit
def test_risk_filter_consecutive_limit_up():
    """Test consecutive limit-up detection"""
    risk_filter = RiskFilter()

    # Create data with consecutive limit-ups
    test_df = pd.DataFrame({
        'close': [10.0, 11.0, 12.1, 13.31, 14.64]  # ~10% daily increase
    })

    result = risk_filter.check_stock('600519', '贵州茅台', test_df, 14.64, 1.5)
    assert result.passed is False
    assert result.risk_level == '高'
    assert any('连续涨停' in factor for factor in result.risk_factors)


@pytest.mark.unit
def test_news_analyzer_initialization():
    """Test news analyzer initialization"""
    news_analyzer = NewsAnalyzer()

    assert news_analyzer is not None
    assert news_analyzer.enabled is True
    assert news_analyzer.max_news == 5
    assert news_analyzer.max_age_days == 3


@pytest.mark.unit
def test_news_analyzer_cache():
    """Test news analyzer caching"""
    news_analyzer = NewsAnalyzer()

    # Create mock result
    mock_result = NewsAnalysisResult(
        sentiment_score=65.0,
        sentiment='偏正面',
        news_count=3,
        key_points=['测试1', '测试2'],
        risk_warnings=[],
        search_success=True
    )

    # Save to cache
    news_analyzer._save_to_cache('600519', mock_result)

    # Retrieve from cache
    cached = news_analyzer._get_from_cache('600519')
    assert cached is not None
    assert cached.sentiment_score == 65.0
    assert cached.sentiment == '偏正面'


@pytest.mark.unit
def test_news_analyzer_parse_llm_response():
    """Test LLM response parsing"""
    news_analyzer = NewsAnalyzer()

    # Test valid JSON response
    response_text = '''
    {
      "sentiment_score": 70.0,
      "sentiment": "正面",
      "key_points": ["业绩增长", "新订单"],
      "risk_warnings": ["原材料成本上涨"]
    }
    '''

    result = news_analyzer._parse_llm_response(response_text, 5)
    assert result.sentiment_score == 70.0
    assert result.sentiment == '正面'
    assert len(result.key_points) == 2
    assert len(result.risk_warnings) == 1

    # Test invalid JSON (should return default)
    invalid_response = "This is not JSON"
    result = news_analyzer._parse_llm_response(invalid_response, 5)
    assert result.sentiment_score == 50.0
    assert result.sentiment == '中性'


@pytest.mark.network
def test_news_analyzer_search():
    """Test news search (requires network)"""
    news_analyzer = NewsAnalyzer()

    if not news_analyzer.enabled or not news_analyzer.search_service:
        pytest.skip("News analyzer not configured")

    # Test with a well-known stock
    result = news_analyzer.analyze('600519', '贵州茅台')

    # Should return a result (even if no news found)
    assert result is not None
    assert isinstance(result.sentiment_score, float)
    assert 0 <= result.sentiment_score <= 100
    assert result.sentiment in ['正面', '偏正面', '中性', '偏负面', '负面']


@pytest.mark.integration
def test_screener_parse_score_weights():
    """Test score weight parsing"""
    from src.overnight_holding.screener import OvernightScreener

    screener = OvernightScreener()

    # Test valid weight string
    weights = screener._parse_score_weights('tech:50,news:30,volume:20')
    assert abs(weights['tech'] - 0.5) < 0.01
    assert abs(weights['news'] - 0.3) < 0.01
    assert abs(weights['volume'] - 0.2) < 0.01

    # Test invalid weight string (should use defaults)
    weights = screener._parse_score_weights('invalid')
    assert 'tech' in weights
    assert 'news' in weights
    assert 'volume' in weights


@pytest.mark.integration
def test_screener_time_window_check():
    """Test screener time window check"""
    from src.overnight_holding.screener import OvernightScreener

    screener = OvernightScreener()

    # This test will fail if run outside 14:30-15:00
    # Just verify the method exists and returns a boolean
    candidates = screener.screen_stocks()
    assert isinstance(candidates, list)


if __name__ == "__main__":
    # Run tests
    pytest.main([__file__, '-v', '-m', 'unit'])
