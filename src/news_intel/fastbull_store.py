# -*- coding: utf-8 -*-
"""Local JSON store for FastBull express news."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import logging
from pathlib import Path
import threading
from typing import Any, Dict, Iterable, List, Optional

from src.news_intel.fastbull_client import FastBullNewsBundle, FastBullNewsItem

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FastBullStoreStats:
    """Result of a store merge operation."""

    total: int
    added: int
    updated: int
    pruned: int
    path: str


class FastBullNewsStore:
    """Persist FastBull news to a local JSON file for analysis and backtesting."""

    SCHEMA_VERSION = 1

    def __init__(self, path: str | Path, *, retention_days: int = 7) -> None:
        self.path = Path(path)
        self.retention_days = max(1, int(retention_days or 7))
        self._lock = threading.RLock()

    def load_recent(self, *, days: Optional[int] = None, limit: Optional[int] = None) -> List[FastBullNewsItem]:
        """Load recent news items from the local JSON cache."""
        items = self.load_recent_all(days=days)
        items.sort(key=lambda item: item.released_at, reverse=True)
        if limit is not None:
            return items[: max(1, int(limit))]
        return items

    def load_recent_all(self, *, days: Optional[int] = None) -> List[FastBullNewsItem]:
        """Load all cached items inside the requested retention window."""
        cutoff = datetime.now() - timedelta(days=max(1, int(days or self.retention_days)))
        return [item for item in self.load_all() if item.released_at >= cutoff]

    def count_recent(self, *, days: Optional[int] = None) -> int:
        """Count cached items inside the requested retention window."""
        return len(self.load_recent_all(days=days))

    def load_all(self) -> List[FastBullNewsItem]:
        """Load all valid cached news items."""
        with self._lock:
            payload = self._read_payload()
            raw_items = payload.get("items") if isinstance(payload, dict) else []
            if not isinstance(raw_items, list):
                return []

            items: List[FastBullNewsItem] = []
            for raw in raw_items:
                item = self._item_from_dict(raw)
                if item is not None:
                    items.append(item)
            items.sort(key=lambda item: item.released_at, reverse=True)
            return items

    def merge_bundle(self, bundle: FastBullNewsBundle) -> FastBullStoreStats:
        """Merge one fetched FastBull bundle into the local cache."""
        return self.merge_items(bundle.items)

    def merge_items(self, items: Iterable[FastBullNewsItem]) -> FastBullStoreStats:
        """Merge news items into the local cache with ID-based deduplication."""
        with self._lock:
            existing = {item.news_id: item for item in self.load_all()}
            added = 0
            updated = 0
            now_iso = datetime.now().isoformat()

            for item in items:
                if item.news_id in existing:
                    updated += 1
                else:
                    added += 1
                existing[item.news_id] = item

            cutoff = datetime.now() - timedelta(days=self.retention_days)
            before_prune = len(existing)
            retained = [item for item in existing.values() if item.released_at >= cutoff]
            retained.sort(key=lambda item: item.released_at, reverse=True)
            pruned = before_prune - len(retained)

            payload = {
                "schema_version": self.SCHEMA_VERSION,
                "updated_at": now_iso,
                "retention_days": self.retention_days,
                "items": [self._item_to_dict(item, collected_at=now_iso) for item in retained],
            }
            self._write_payload(payload)
            return FastBullStoreStats(
                total=len(retained),
                added=added,
                updated=updated,
                pruned=pruned,
                path=str(self.path),
            )

    def _read_payload(self) -> Dict[str, Any]:
        """Read the raw JSON payload, returning an empty payload on first use."""
        if not self.path.exists():
            return {"schema_version": self.SCHEMA_VERSION, "items": []}

        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed to read FastBull news cache %s: %s", self.path, exc)
            return {"schema_version": self.SCHEMA_VERSION, "items": []}

    def _write_payload(self, payload: Dict[str, Any]) -> None:
        """Atomically write the JSON payload."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.path.with_suffix(f"{self.path.suffix}.tmp")
        temp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temp_path.replace(self.path)

    @staticmethod
    def _item_to_dict(item: FastBullNewsItem, *, collected_at: str) -> Dict[str, Any]:
        """Convert a FastBull item to JSON-compatible data."""
        raw = dict(item.raw or {})
        return {
            "news_id": item.news_id,
            "title": item.title,
            "released_at": item.released_at.isoformat(),
            "url": item.url,
            "tags": item.tags,
            "important": item.important,
            "path": item.path,
            "raw": raw,
            "collected_at": raw.get("collected_at") or collected_at,
        }

    @staticmethod
    def _item_from_dict(raw: Any) -> Optional[FastBullNewsItem]:
        """Convert one JSON row into a FastBull item."""
        if not isinstance(raw, dict):
            return None
        try:
            news_id = str(raw.get("news_id") or "").strip()
            title = str(raw.get("title") or "").strip()
            released_raw = str(raw.get("released_at") or "").strip()
            released_at = datetime.fromisoformat(released_raw)
            url = str(raw.get("url") or "").strip()
            tags_raw = raw.get("tags") or []
            tags = [str(tag).strip() for tag in tags_raw if str(tag).strip()] if isinstance(tags_raw, list) else []
            item_raw = raw.get("raw") if isinstance(raw.get("raw"), dict) else {}
        except (TypeError, ValueError) as exc:
            logger.debug("Skipping invalid cached FastBull item: %s", exc)
            return None

        if not news_id or not title:
            return None

        return FastBullNewsItem(
            news_id=news_id,
            title=title,
            released_at=released_at,
            url=url,
            tags=tags,
            important=bool(raw.get("important")),
            path=str(raw.get("path") or "").strip() or None,
            raw=item_raw,
        )
