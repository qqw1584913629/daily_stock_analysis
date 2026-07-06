"""
Test script for news intelligence module (Phase 1)

Usage:
    python tests/test_news_intel_module.py
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import logging
from datetime import datetime, timedelta

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def test_models():
    """Test data models"""
    logger.info("=== Testing Data Models ===")
    from src.news_intel.models import NewsItem, NewsSignal

    # Test NewsItem
    news_item = NewsItem(
        news_id="test_001",
        title="测试新闻标题",
        content="测试新闻内容",
        source="测试来源",
        url="https://example.com/news/1",
        published_at=datetime.now(),
    )
    logger.info(f"✓ NewsItem created: {news_item.title}")

    # Test NewsSignal
    signal = NewsSignal(
        news_id="test_001",
        title="测试新闻标题",
        source="测试来源",
        published_at=datetime.now(),
        collected_at=datetime.now(),
        event_type="政策",
        sentiment="bullish",
        confidence=0.85,
        affected_sectors=["新能源", "半导体"],
        affected_stocks=[{"code": "600519", "name": "贵州茅台", "impact": "positive"}],
        impact_level="major",
        time_horizon="medium",
        reasoning="测试分析理由",
    )
    logger.info(f"✓ NewsSignal created: {signal.sentiment}, confidence={signal.confidence}")


def test_knowledge_base():
    """Test knowledge base"""
    logger.info("\n=== Testing Knowledge Base ===")
    from src.news_intel.knowledge_base import KnowledgeBase

    kb = KnowledgeBase()

    # Test industry matching
    text = "新能源汽车政策利好，电动车行业迎来发展机遇"
    industries = kb.match_industries(text)
    logger.info(f"✓ Matched industries: {industries}")

    # Test stock matching
    stocks = kb.get_related_stocks(industries)
    logger.info(f"✓ Related stocks: {[s['name'] for s in stocks[:3]]}")

    # Test sentiment detection
    sentiment = kb.detect_sentiment(text)
    logger.info(f"✓ Detected sentiment: {sentiment}")


def test_llm_limiter():
    """Test LLM call limiter"""
    logger.info("\n=== Testing LLM Call Limiter ===")
    from src.news_intel.llm_limiter import LLMCallLimiter

    limiter = LLMCallLimiter(max_calls_per_day=10)

    # Test increment
    for i in range(12):
        allowed = limiter.increment()
        used, total = limiter.get_usage()
        logger.info(f"Call {i+1}: allowed={allowed}, usage={used}/{total}")

    # Test reset
    limiter.reset()
    used, total = limiter.get_usage()
    logger.info(f"✓ After reset: usage={used}/{total}")


def test_filter():
    """Test news filter"""
    logger.info("\n=== Testing News Filter ===")
    from src.news_intel.filter import NewsFilter
    from src.news_intel.models import NewsItem
    from src.config import get_config

    config = get_config()
    news_filter = NewsFilter(config)

    # Create test news items
    news_items = [
        NewsItem(
            news_id="test_001",
            title="证监会发布新政策支持新能源产业发展",
            content="政策内容...",
            source="证券时报",
            url="https://example.com/1",
            published_at=datetime.now(),
        ),
        NewsItem(
            news_id="test_002",
            title="某明星结婚了",
            content="娱乐新闻...",
            source="娱乐八卦",
            url="https://example.com/2",
            published_at=datetime.now(),
        ),
        NewsItem(
            news_id="test_003",
            title="贵州茅台发布年度财报，业绩增长超预期",
            content="财报内容...",
            source="东方财富",
            url="https://example.com/3",
            published_at=datetime.now(),
        ),
    ]

    # Test Level 1 filter
    level1_passed = news_filter.filter_level1(news_items)
    logger.info(f"✓ Level 1 filter: {len(level1_passed)}/{len(news_items)} passed")

    # Test Level 2 filter
    level2_passed = news_filter.filter_level2(level1_passed)
    logger.info(f"✓ Level 2 filter: {len(level2_passed)}/{len(level1_passed)} passed")


def test_database():
    """Test database operations"""
    logger.info("\n=== Testing Database Operations ===")
    from src.storage import get_db

    db = get_db()

    # Test save signal
    signal_dict = {
        "news_id": f"test_{datetime.now().timestamp()}",
        "title": "测试信号",
        "source": "测试来源",
        "published_at": datetime.now(),
        "collected_at": datetime.now(),
        "event_type": "政策",
        "sentiment": "bullish",
        "confidence": 0.85,
        "affected_sectors": '["新能源"]',
        "affected_stocks": '[{"code": "600519", "name": "贵州茅台", "impact": "positive"}]',
        "impact_level": "major",
        "time_horizon": "medium",
        "reasoning": "测试理由",
    }

    success = db.save_news_signal(signal_dict)
    logger.info(f"✓ Save signal: {success}")

    # Test query signals
    cutoff_time = datetime.now() - timedelta(hours=24)
    signals = db.get_news_signals_by_stock("600519", cutoff_time)
    logger.info(f"✓ Query signals: found {len(signals)} signals for 600519")


def test_sentiment_provider():
    """Test sentiment provider"""
    logger.info("\n=== Testing Sentiment Provider ===")
    from src.news_intel.sentiment_provider import SentimentProvider
    from src.storage import get_db

    db = get_db()
    provider = SentimentProvider(db)

    # Test get sentiment score
    score = provider.get_sentiment_score("600519", lookback_hours=24)
    logger.info(f"✓ Sentiment score for 600519: {score:.1f}")

    # Test get signal summary
    summary = provider.get_signal_summary("600519", lookback_hours=24)
    logger.info(f"✓ Signal summary: {summary['total_signals']} signals, score={summary['sentiment_score']:.1f}")


def main():
    """Run all tests"""
    logger.info("Starting News Intelligence Module Tests\n")

    try:
        test_models()
        test_knowledge_base()
        test_llm_limiter()
        test_filter()
        test_database()
        test_sentiment_provider()

        logger.info("\n" + "=" * 60)
        logger.info("✓ All tests passed!")
        logger.info("=" * 60)

    except Exception as e:
        logger.error(f"\n✗ Test failed: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
