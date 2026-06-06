"""
Sentiment provider for quantitative module
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)


class SentimentProvider:
    """Provide real-time sentiment scores for stocks based on news signals"""

    def __init__(self, db_manager):
        self.db_manager = db_manager

    def get_sentiment_score(self, code: str, lookback_hours: int = 24) -> float:
        """
        Get sentiment score for a stock (0-100)

        Strategy:
        1. Query news_signals table for recent signals
        2. Calculate weighted average:
           - Bullish signals: +score
           - Bearish signals: -score
           - Weight by confidence and recency
        3. Return 50 + adjustment, clamped to [0, 100]

        Args:
            code: Stock code
            lookback_hours: Time window in hours

        Returns:
            Sentiment score (0-100), 50 is neutral
        """
        try:
            # Get recent signals for this stock
            signals = self._get_recent_signals(code, lookback_hours)

            if not signals:
                logger.debug(f"No recent signals for {code}, returning neutral score")
                return 50.0

            # Calculate weighted score
            total_weight = 0.0
            weighted_sum = 0.0

            for signal in signals:
                # Parse signal data
                sentiment = signal.get("sentiment", "neutral")
                confidence = signal.get("confidence", 0.5)
                published_at = signal.get("published_at")

                # Calculate recency weight (exponential decay)
                recency_weight = self._calculate_recency_weight(published_at, lookback_hours)

                # Calculate sentiment value (-1 to +1)
                if sentiment == "bullish":
                    sentiment_value = 1.0
                elif sentiment == "bearish":
                    sentiment_value = -1.0
                else:
                    sentiment_value = 0.0

                # Combined weight
                weight = confidence * recency_weight
                weighted_sum += sentiment_value * weight
                total_weight += weight

            # Calculate final score
            if total_weight > 0:
                # Average sentiment (-1 to +1)
                avg_sentiment = weighted_sum / total_weight

                # Convert to 0-100 scale
                # -1 -> 0, 0 -> 50, +1 -> 100
                score = 50 + (avg_sentiment * 50)

                # Clamp to [0, 100]
                score = max(0.0, min(100.0, score))

                logger.debug(
                    f"Sentiment score for {code}: {score:.1f} "
                    f"(signals={len(signals)}, avg_sentiment={avg_sentiment:.2f})"
                )

                return score
            else:
                return 50.0

        except Exception as e:
            logger.error(f"Failed to get sentiment score for {code}: {e}")
            return 50.0  # Fallback to neutral

    def _get_recent_signals(self, code: str, lookback_hours: int) -> list:
        """
        Get recent signals for a stock

        Args:
            code: Stock code
            lookback_hours: Time window in hours

        Returns:
            List of signal dicts
        """
        try:
            cutoff_time = datetime.now() - timedelta(hours=lookback_hours)

            # Query database
            signals = self.db_manager.get_news_signals_by_stock(code, cutoff_time)

            # Parse JSON fields
            parsed_signals = []
            for signal in signals:
                signal_dict = {
                    "news_id": signal.news_id,
                    "title": signal.title,
                    "sentiment": signal.sentiment,
                    "confidence": signal.confidence,
                    "published_at": signal.published_at,
                    "event_type": signal.event_type,
                    "impact_level": signal.impact_level,
                }
                parsed_signals.append(signal_dict)

            return parsed_signals

        except Exception as e:
            logger.error(f"Failed to query signals for {code}: {e}")
            return []

    def _calculate_recency_weight(
        self, published_at: datetime, lookback_hours: int
    ) -> float:
        """
        Calculate recency weight (exponential decay)

        Args:
            published_at: Signal publish time
            lookback_hours: Time window in hours

        Returns:
            Weight (0-1), newer signals have higher weight
        """
        if not published_at:
            return 0.5

        # Calculate age in hours
        age_hours = (datetime.now() - published_at).total_seconds() / 3600

        # Exponential decay: weight = e^(-age/half_life)
        # half_life = lookback_hours / 3 (weight drops to 0.5 at 1/3 of window)
        half_life = lookback_hours / 3
        weight = 2 ** (-age_hours / half_life)

        return max(0.0, min(1.0, weight))

    def get_signal_summary(self, code: str, lookback_hours: int = 24) -> dict:
        """
        Get detailed signal summary for a stock

        Args:
            code: Stock code
            lookback_hours: Time window in hours

        Returns:
            Summary dict with counts and recent signals
        """
        try:
            signals = self._get_recent_signals(code, lookback_hours)

            bullish_count = sum(1 for s in signals if s["sentiment"] == "bullish")
            bearish_count = sum(1 for s in signals if s["sentiment"] == "bearish")
            neutral_count = sum(1 for s in signals if s["sentiment"] == "neutral")

            # Get top 3 most confident signals
            top_signals = sorted(signals, key=lambda x: x["confidence"], reverse=True)[:3]

            return {
                "total_signals": len(signals),
                "bullish_count": bullish_count,
                "bearish_count": bearish_count,
                "neutral_count": neutral_count,
                "sentiment_score": self.get_sentiment_score(code, lookback_hours),
                "top_signals": [
                    {
                        "title": s["title"],
                        "sentiment": s["sentiment"],
                        "confidence": s["confidence"],
                        "event_type": s["event_type"],
                    }
                    for s in top_signals
                ],
            }

        except Exception as e:
            logger.error(f"Failed to get signal summary for {code}: {e}")
            return {
                "total_signals": 0,
                "bullish_count": 0,
                "bearish_count": 0,
                "neutral_count": 0,
                "sentiment_score": 50.0,
                "top_signals": [],
            }
