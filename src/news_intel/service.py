"""
News Intelligence Service - Main service for continuous news monitoring
"""

import logging
import time
from typing import List, Optional
from datetime import datetime, timedelta

from src.news_intel.models import NewsItem, NewsSignal
from src.news_intel.collector import NewsCollector
from src.news_intel.filter import NewsFilter
from src.news_intel.signal_generator import SignalGenerator
from src.news_intel.llm_limiter import LLMCallLimiter
from src.scheduler import GracefulShutdown

logger = logging.getLogger(__name__)


class NewsIntelService:
    """Main service for news intelligence monitoring"""

    def __init__(self, config, db_manager, analyzer, notification_service=None):
        self.config = config
        self.db_manager = db_manager
        self.analyzer = analyzer
        self.notification_service = notification_service

        # Initialize components
        self.collector = NewsCollector(db_manager, config)
        self.filter = NewsFilter(config, analyzer)
        self.signal_generator = SignalGenerator(config, analyzer, db_manager)

        # LLM call limiter
        max_calls = getattr(config, "news_intel_max_llm_calls_per_day", 200)
        self.llm_limiter = LLMCallLimiter(max_calls)

        # Graceful shutdown
        self.shutdown = GracefulShutdown()

        # Poll interval
        self.poll_interval = getattr(config, "news_intel_poll_interval", 300)  # 5 minutes

        # Notification threshold
        self.notify_threshold = getattr(config, "news_intel_notify_threshold", 0.8)

    def run(self):
        """
        Continuous running mode

        Polls news sources at regular intervals until shutdown signal
        """
        logger.info("Starting News Intelligence Service (continuous mode)")
        logger.info(f"Poll interval: {self.poll_interval}s")
        logger.info(f"LLM call limit: {self.llm_limiter.max_calls_per_day}/day")

        iteration = 0

        while not self.shutdown.should_exit:
            iteration += 1
            logger.info(f"=== Iteration {iteration} ===")

            try:
                # Run one iteration
                signals = self.run_once()

                # Log summary
                used, total = self.llm_limiter.get_usage()
                logger.info(
                    f"Iteration {iteration} complete: {len(signals)} signals generated, "
                    f"LLM calls: {used}/{total}"
                )

            except Exception as e:
                logger.error(f"Error in iteration {iteration}: {e}", exc_info=True)

            # Sleep until next iteration
            if not self.shutdown.should_exit:
                logger.info(f"Sleeping for {self.poll_interval}s...")
                time.sleep(self.poll_interval)

        logger.info("News Intelligence Service stopped")

    def run_once(self) -> List[NewsSignal]:
        """
        Single run: collect → filter → analyze → notify

        Returns:
            List of generated signals
        """
        logger.info("Starting single run...")

        # Step 1: Collect news
        logger.info("Step 1: Collecting news...")
        news_items = self.collector.collect()

        if not news_items:
            logger.info("No new news items collected")
            return []

        # Step 2: Filter news (3 levels)
        logger.info(f"Step 2: Filtering {len(news_items)} news items...")
        filtered_items = self.filter.filter_all(news_items, self.llm_limiter)

        if not filtered_items:
            logger.info("No news items passed filtering")
            return []

        # Step 3: Generate signals
        logger.info(f"Step 3: Generating signals for {len(filtered_items)} news items...")
        signals = self.signal_generator.generate_batch(filtered_items, self.llm_limiter)

        if not signals:
            logger.info("No signals generated")
            return []

        # Step 4: Send notifications
        logger.info(f"Step 4: Sending notifications for {len(signals)} signals...")
        self._send_notifications(signals)

        logger.info(f"Single run complete: {len(signals)} signals generated")
        return signals

    def backfill(self, hours: int):
        """
        Backfill historical news

        Args:
            hours: Number of hours to backfill
        """
        logger.info(f"Starting backfill for last {hours} hours...")

        # For backfill, we need to:
        # 1. Adjust collector's dedup window
        # 2. Run once
        # 3. Restore original settings

        original_window = self.collector.dedup_window_hours
        self.collector.dedup_window_hours = hours

        try:
            signals = self.run_once()
            logger.info(f"Backfill complete: {len(signals)} signals generated")
            return signals

        finally:
            self.collector.dedup_window_hours = original_window

    def _send_notifications(self, signals: List[NewsSignal]):
        """
        Send notifications for high-confidence signals

        Args:
            signals: List of NewsSignal objects
        """
        if not self.notification_service:
            logger.info("No notification service configured, skipping notifications")
            return

        # Filter signals by confidence threshold
        high_confidence_signals = [
            s for s in signals if s.confidence >= self.notify_threshold
        ]

        if not high_confidence_signals:
            logger.info(
                f"No signals above notification threshold ({self.notify_threshold})"
            )
            return

        logger.info(
            f"Sending notifications for {len(high_confidence_signals)} high-confidence signals"
        )

        for signal in high_confidence_signals:
            try:
                # Generate notification content
                content = self._format_notification(signal)

                # Send notification
                success = self.notification_service.send(content)

                if success:
                    # Mark as notified
                    signal.notified = True
                    signal.notified_at = datetime.now()
                    self.db_manager.update_news_signal_notification(
                        signal.news_id, True, signal.notified_at
                    )
                    logger.info(f"Notification sent for signal: {signal.news_id}")
                else:
                    logger.warning(f"Failed to send notification for signal: {signal.news_id}")

            except Exception as e:
                logger.error(f"Error sending notification for signal {signal.news_id}: {e}")

    def _format_notification(self, signal: NewsSignal) -> str:
        """
        Format signal as notification message

        Args:
            signal: NewsSignal

        Returns:
            Formatted markdown message
        """
        # Sentiment emoji
        sentiment_emoji = {
            "bullish": "📈",
            "bearish": "📉",
            "neutral": "➡️",
        }

        # Impact emoji
        impact_emoji = {
            "major": "🔴",
            "moderate": "🟡",
            "minor": "🟢",
        }

        # Format affected stocks
        stocks_text = ""
        if signal.affected_stocks:
            stocks_list = [
                f"{s['name']}({s['code']})" for s in signal.affected_stocks[:5]
            ]
            stocks_text = "、".join(stocks_list)
            if len(signal.affected_stocks) > 5:
                stocks_text += f" 等{len(signal.affected_stocks)}只"

        # Format sectors
        sectors_text = "、".join(signal.affected_sectors) if signal.affected_sectors else "未知"

        message = f"""## {sentiment_emoji.get(signal.sentiment, '❓')} 新闻情报信号

**标题**: {signal.title}

**事件类型**: {signal.event_type}
**市场情绪**: {signal.sentiment.upper()}
**置信度**: {signal.confidence:.0%}
**影响程度**: {impact_emoji.get(signal.impact_level, '⚪')} {signal.impact_level.upper()}
**时间跨度**: {signal.time_horizon}

**受影响行业**: {sectors_text}

**相关股票**: {stocks_text if stocks_text else "暂无"}

**分析理由**:
{signal.reasoning}

---
**来源**: {signal.source}
**发布时间**: {signal.published_at.strftime('%Y-%m-%d %H:%M')}

⚠️ 本信息仅供参考，不构成投资建议
"""

        return message

    def get_status(self) -> dict:
        """
        Get service status

        Returns:
            Status dict
        """
        used, total = self.llm_limiter.get_usage()

        return {
            "running": not self.shutdown.should_exit,
            "poll_interval": self.poll_interval,
            "llm_calls_used": used,
            "llm_calls_total": total,
            "llm_calls_remaining": self.llm_limiter.get_remaining(),
        }
