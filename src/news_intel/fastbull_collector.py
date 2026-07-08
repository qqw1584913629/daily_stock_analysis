# -*- coding: utf-8 -*-
"""Background collector for FastBull express news."""

from __future__ import annotations

import logging
import threading
import time
from typing import Optional

from src.news_intel.fastbull_client import FastBullExpressClient
from src.news_intel.fastbull_store import FastBullNewsStore, FastBullStoreStats

logger = logging.getLogger(__name__)


class FastBullNewsCacheCollector:
    """Poll FastBull on a fixed interval and persist news to the local JSON cache."""

    def __init__(
        self,
        *,
        client: FastBullExpressClient,
        store: FastBullNewsStore,
        interval_seconds: float = 5.0,
        page_size: int = 100,
        feed_mode: str = "all",
    ) -> None:
        self.client = client
        self.store = store
        self.interval_seconds = max(1.0, float(interval_seconds or 5.0))
        self.page_size = max(1, min(int(page_size or 100), 100))
        self.feed_mode = feed_mode or "all"
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @property
    def is_running(self) -> bool:
        """Return whether the background thread is alive."""
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Start the collector thread."""
        if self.is_running:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name="fastbull-news-cache-collector",
            daemon=True,
        )
        self._thread.start()
        logger.info("FastBull news cache collector started; interval=%ss", self.interval_seconds)

    def stop(self, timeout: float = 5.0) -> None:
        """Stop the collector thread."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
        logger.info("FastBull news cache collector stopped")

    def run_once(self) -> Optional[FastBullStoreStats]:
        """Fetch one page from FastBull and merge it into the cache."""
        bundle = self.client.fetch_bundle(limit=self.page_size, feed_mode=self.feed_mode)
        stats = self.store.merge_bundle(bundle)
        logger.info(
            "FastBull cache updated: total=%s added=%s updated=%s pruned=%s",
            stats.total,
            stats.added,
            stats.updated,
            stats.pruned,
        )
        return stats

    def _run_loop(self) -> None:
        """Run until stopped, fetching immediately and then on the configured interval."""
        while not self._stop_event.is_set():
            started_at = time.monotonic()
            try:
                self.run_once()
            except Exception as exc:
                logger.warning("FastBull cache collector tick failed: %s", exc)
            elapsed = time.monotonic() - started_at
            wait_seconds = max(0.0, self.interval_seconds - elapsed)
            self._stop_event.wait(wait_seconds)
