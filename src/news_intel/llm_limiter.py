"""
LLM call limiter to control daily API usage
"""

import threading
from datetime import datetime, date
from typing import Optional
import logging

logger = logging.getLogger(__name__)


class LLMCallLimiter:
    """Thread-safe LLM call counter with daily limit"""

    def __init__(self, max_calls_per_day: int = 200):
        self.max_calls_per_day = max_calls_per_day
        self._lock = threading.Lock()
        self._call_count = 0
        self._current_date = date.today()
        self._warned_90_percent = False

    def can_call(self) -> bool:
        """Check if we can make another LLM call"""
        with self._lock:
            self._reset_if_new_day()
            return self._call_count < self.max_calls_per_day

    def increment(self) -> bool:
        """
        Increment call counter

        Returns:
            True if call was allowed, False if limit exceeded
        """
        with self._lock:
            self._reset_if_new_day()

            if self._call_count >= self.max_calls_per_day:
                logger.warning(
                    f"LLM call limit reached: {self._call_count}/{self.max_calls_per_day}"
                )
                return False

            self._call_count += 1

            # Warn at 90% threshold
            if not self._warned_90_percent and self._call_count >= self.max_calls_per_day * 0.9:
                logger.warning(
                    f"LLM call limit approaching: {self._call_count}/{self.max_calls_per_day} (90%)"
                )
                self._warned_90_percent = True

            return True

    def get_remaining(self) -> int:
        """Get remaining calls for today"""
        with self._lock:
            self._reset_if_new_day()
            return max(0, self.max_calls_per_day - self._call_count)

    def get_usage(self) -> tuple[int, int]:
        """Get (used, total) calls"""
        with self._lock:
            self._reset_if_new_day()
            return (self._call_count, self.max_calls_per_day)

    def _reset_if_new_day(self):
        """Reset counter if date changed (called with lock held)"""
        today = date.today()
        if today != self._current_date:
            logger.info(
                f"New day detected, resetting LLM call counter. "
                f"Previous day usage: {self._call_count}/{self.max_calls_per_day}"
            )
            self._call_count = 0
            self._current_date = today
            self._warned_90_percent = False

    def reset(self):
        """Manually reset counter (for testing)"""
        with self._lock:
            self._call_count = 0
            self._current_date = date.today()
            self._warned_90_percent = False
            logger.info("LLM call counter manually reset")
