"""
News Intelligence Module

Real-time news monitoring and analysis system for stock market.
Provides sentiment scoring and trading signals based on news events.
"""

from src.news_intel.service import NewsIntelService
from src.news_intel.sentiment_provider import SentimentProvider
from src.news_intel.models import NewsItem, NewsSignal

__all__ = [
    "NewsIntelService",
    "SentimentProvider",
    "NewsItem",
    "NewsSignal",
]
