"""
News collector - fetch news from multiple sources
"""

import hashlib
import logging
from datetime import datetime, timedelta
from typing import List, Optional
from difflib import SequenceMatcher

from src.news_intel.models import NewsItem

logger = logging.getLogger(__name__)


class NewsCollector:
    """Collect news from multiple sources"""

    def __init__(self, db_manager, config):
        self.db_manager = db_manager
        self.config = config
        self.dedup_window_hours = getattr(config, "news_intel_dedup_window_hours", 24)

    def collect(self) -> List[NewsItem]:
        """
        Collect news from all enabled sources

        Returns:
            List of deduplicated NewsItem objects
        """
        all_news = []

        # Source 1: AkShare 东方财富快讯
        if getattr(self.config, "news_intel_use_akshare", True):
            try:
                akshare_news = self._collect_from_akshare()
                all_news.extend(akshare_news)
                logger.info(f"Collected {len(akshare_news)} news from AkShare")
            except Exception as e:
                logger.error(f"Failed to collect from AkShare: {e}")

        # Source 2: SearchService (future implementation)
        if getattr(self.config, "news_intel_use_search", False):
            try:
                search_news = self._collect_from_search()
                all_news.extend(search_news)
                logger.info(f"Collected {len(search_news)} news from SearchService")
            except Exception as e:
                logger.error(f"Failed to collect from SearchService: {e}")

        # Deduplicate
        deduplicated = self._deduplicate(all_news)
        logger.info(f"Total collected: {len(all_news)}, after dedup: {len(deduplicated)}")

        return deduplicated

    def _collect_from_akshare(self) -> List[NewsItem]:
        """
        Collect news from AkShare 东方财富快讯

        Returns:
            List of NewsItem objects
        """
        try:
            import akshare as ak
        except ImportError:
            logger.warning("AkShare not installed, skipping")
            return []

        news_items = []

        try:
            # Get 东方财富快讯
            df = ak.stock_news_em()

            if df is None or df.empty:
                logger.warning("AkShare returned empty data")
                return []

            logger.info(f"AkShare returned {len(df)} rows")

            # Convert to NewsItem
            for _, row in df.iterrows():
                try:
                    # AkShare 列名（使用索引访问避免编码问题）
                    # 0: 关键词, 1: 新闻标题, 2: 新闻内容, 3: 发布时间, 4: 新闻来源, 5: 新闻链接
                    cols = df.columns.tolist()

                    # Parse datetime
                    published_at = self._parse_datetime(str(row[cols[3]]))  # 发布时间
                    if not published_at:
                        logger.debug(f"Failed to parse datetime: {row[cols[3]]}")
                        continue

                    # Skip old news
                    age_hours = (datetime.now() - published_at).total_seconds() / 3600
                    if age_hours > self.dedup_window_hours:
                        logger.debug(f"Skipping old news: {age_hours:.1f} hours old")
                        continue

                    # Generate news_id from URL
                    url = str(row[cols[5]])  # 新闻链接
                    if not url or url == 'nan':
                        logger.debug("Skipping news without URL")
                        continue

                    news_id = hashlib.md5(url.encode()).hexdigest()

                    news_item = NewsItem(
                        news_id=news_id,
                        title=str(row[cols[1]]),  # 新闻标题
                        content=str(row[cols[2]]),  # 新闻内容
                        source=str(row[cols[4]]) if row[cols[4]] else "东方财富",  # 新闻来源
                        url=url,
                        published_at=published_at,
                    )

                    news_items.append(news_item)
                    logger.debug(f"Collected news: {news_item.title[:30]}...")

                except Exception as e:
                    logger.warning(f"Failed to parse AkShare row: {e}")
                    continue

        except Exception as e:
            logger.error(f"AkShare API error: {e}")

        logger.info(f"Successfully parsed {len(news_items)} news items from AkShare")
        return news_items

    def _collect_from_search(self) -> List[NewsItem]:
        """
        Collect news from SearchService (政策搜索)

        Returns:
            List of NewsItem objects
        """
        # TODO: Implement SearchService integration
        # This will be implemented in Phase 2
        return []

    def _deduplicate(self, news_items: List[NewsItem]) -> List[NewsItem]:
        """
        Deduplicate news items

        Strategy:
        1. URL exact match (check database)
        2. Title similarity (SequenceMatcher > 0.7)

        Args:
            news_items: List of NewsItem objects

        Returns:
            Deduplicated list
        """
        if not news_items:
            return []

        # Step 1: Filter out URLs already in database
        cutoff_time = datetime.now() - timedelta(hours=self.dedup_window_hours)
        existing_urls = self._get_existing_urls(cutoff_time)

        filtered = []
        for item in news_items:
            if item.url not in existing_urls:
                filtered.append(item)

        logger.info(f"After URL dedup: {len(filtered)}/{len(news_items)}")

        # Step 2: Title similarity dedup
        deduplicated = []
        seen_titles = []

        for item in filtered:
            is_duplicate = False

            for seen_title in seen_titles:
                similarity = SequenceMatcher(None, item.title, seen_title).ratio()
                if similarity > 0.7:
                    is_duplicate = True
                    break

            if not is_duplicate:
                deduplicated.append(item)
                seen_titles.append(item.title)

        logger.info(f"After title similarity dedup: {len(deduplicated)}/{len(filtered)}")

        return deduplicated

    def _get_existing_urls(self, cutoff_time: datetime) -> set:
        """
        Get existing URLs from database within time window

        Args:
            cutoff_time: Only check URLs after this time

        Returns:
            Set of URLs
        """
        try:
            # Query news_intel table
            recent_news = self.db_manager.get_recent_news(
                hours=self.dedup_window_hours, limit=10000
            )

            urls = {news.url for news in recent_news if news.url}
            return urls

        except Exception as e:
            logger.warning(f"Failed to get existing URLs: {e}")
            return set()

    def _parse_datetime(self, dt_str: str) -> Optional[datetime]:
        """
        Parse datetime string from various formats

        Args:
            dt_str: Datetime string

        Returns:
            datetime object or None
        """
        if not dt_str:
            return None

        # Try common formats
        formats = [
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y/%m/%d %H:%M:%S",
            "%Y/%m/%d %H:%M",
            "%Y年%m月%d日 %H:%M:%S",
            "%Y年%m月%d日 %H:%M",
        ]

        for fmt in formats:
            try:
                return datetime.strptime(dt_str, fmt)
            except ValueError:
                continue

        logger.warning(f"Failed to parse datetime: {dt_str}")
        return None
