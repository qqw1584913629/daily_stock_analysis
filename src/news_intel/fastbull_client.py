# -*- coding: utf-8 -*-
"""FastBull express-news client."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
import logging
import time
from typing import Any, Dict, List, Optional

import requests

logger = logging.getLogger(__name__)


FASTBULL_NEWS_URL = "https://api.fastbull.com/fastbull-news-service/api/getNewsPageByTagIds"


@dataclass(frozen=True)
class FastBullNewsItem:
    """One normalized FastBull express-news item."""

    news_id: str
    title: str
    released_at: datetime
    url: str
    tags: List[str] = field(default_factory=list)
    important: bool = False
    path: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)

    @property
    def content(self) -> str:
        """Return the searchable text used by discovery rules."""
        return self.title


@dataclass(frozen=True)
class FastBullNewsBundle:
    """A page of FastBull express news."""

    items: List[FastBullNewsItem]
    timestamp: Optional[int]
    page_size: int
    feed_mode: str
    locale: str


class FastBullExpressClient:
    """Fetch express news from FastBull using the public web API."""

    LOCALE_TO_LANG = {
        "cn": "zh-cn",
        "zh": "zh-cn",
        "zh-cn": "zh-cn",
        "tw": "zh-tw",
        "en": "en",
    }

    FEED_MODE_TO_TAG_IDS = {
        "all": "-1",
        "recommend": "",
    }

    def __init__(
        self,
        *,
        locale: str = "cn",
        timeout: float = 12.0,
        base_url: str = FASTBULL_NEWS_URL,
    ) -> None:
        self.locale = (locale or "cn").lower()
        self.timeout = timeout
        self.base_url = base_url

    @property
    def api_language(self) -> str:
        """Return the FastBull Lang header value for the configured locale."""
        return self.LOCALE_TO_LANG.get(self.locale, self.locale)

    def fetch_bundle(
        self,
        *,
        limit: int = 100,
        timestamp: Optional[int] = None,
        feed_mode: str = "all",
        include_calendar: bool = False,
        check_important: bool = False,
        tag_ids: Optional[str] = None,
    ) -> FastBullNewsBundle:
        """Fetch one express-news page."""
        page_size = max(1, min(int(limit or 100), 100))
        mode = (feed_mode or "all").lower()
        resolved_tag_ids = tag_ids if tag_ids is not None else self.FEED_MODE_TO_TAG_IDS.get(mode, "-1")

        params = {
            "checkImportant": "1" if check_important else "0",
            "pageSize": str(page_size),
            "timestamp": "" if timestamp is None else str(timestamp),
            "includeCalendar": "1" if include_calendar else "0",
            "tagIds": resolved_tag_ids,
        }
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 Chrome/126 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Lang": self.api_language,
            "Referer": "https://www.fastbull.com/cn/express-news"
            if self.api_language == "zh-cn"
            else "https://www.fastbull.com/express-news",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"
            if self.api_language == "zh-cn"
            else "en-US,en;q=0.9",
        }

        last_error: Optional[Exception] = None
        payload: Dict[str, Any] = {}
        for attempt in range(1, 4):
            try:
                response = requests.get(self.base_url, params=params, headers=headers, timeout=self.timeout)
                response.raise_for_status()
                payload = response.json()
                break
            except (requests.RequestException, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt >= 3:
                    raise
                wait_seconds = 0.8 * attempt
                logger.warning("FastBull fetch failed (attempt %s/3): %s", attempt, exc)
                time.sleep(wait_seconds)

        if not payload and last_error is not None:
            raise RuntimeError(f"FastBull fetch failed: {last_error}") from last_error

        if payload.get("code") != 0:
            raise RuntimeError(f"FastBull returned code={payload.get('code')}: {payload.get('message')}")

        body_message = payload.get("bodyMessage") or "{}"
        body = json.loads(body_message) if isinstance(body_message, str) else body_message
        raw_items = body.get("pageDatas") or []
        items = [self._parse_item(item) for item in raw_items]
        items = [item for item in items if item is not None]

        return FastBullNewsBundle(
            items=items,
            timestamp=body.get("timestamp"),
            page_size=page_size,
            feed_mode=mode,
            locale=self.locale,
        )

    def _parse_item(self, raw: Dict[str, Any]) -> Optional[FastBullNewsItem]:
        """Normalize one FastBull item."""
        news_id = str(raw.get("newsId") or "").strip()
        title = str(raw.get("newsTitle") or "").strip()
        released_ms = raw.get("releasedDate")
        if not title or not released_ms:
            return None

        try:
            released_at = datetime.fromtimestamp(float(released_ms) / 1000)
        except (TypeError, ValueError, OSError):
            logger.debug("Skipping FastBull item with invalid releasedDate: %s", released_ms)
            return None

        path = str(raw.get("path") or news_id or "").strip()
        if not news_id:
            news_id = hashlib.md5(f"{title}|{released_ms}".encode("utf-8")).hexdigest()

        tags_raw = str(raw.get("tags") or "")
        tags = [tag.strip() for tag in tags_raw.split(",") if tag.strip()]
        url_path = path or news_id
        url = f"https://www.fastbull.com/cn/express-news-detail/{url_path}"

        return FastBullNewsItem(
            news_id=news_id,
            title=title,
            released_at=released_at,
            url=url,
            tags=tags,
            important=bool(raw.get("important")),
            path=path,
            raw=raw,
        )
