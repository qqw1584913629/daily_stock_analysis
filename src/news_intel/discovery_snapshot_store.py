# -*- coding: utf-8 -*-
"""SQLite-backed store for versioned discovery signal snapshots."""

from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json
import logging
from pathlib import Path
import threading
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import desc, insert, select

from src.storage import DatabaseManager, DiscoverySignalSnapshot

logger = logging.getLogger(__name__)


class DiscoverySignalSnapshotStore:
    """Persist discovery signals in SQLite with optional legacy JSONL import."""

    SCHEMA_VERSION = 2
    DEFAULT_SIGNAL_VERSION = "discovery_signal_v3"

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        db: Optional[DatabaseManager] = None,
    ) -> None:
        self.legacy_path = Path(path) if path else None
        self.db = db
        self._lock = threading.RLock()
        self._legacy_loaded_mtime: Optional[float] = None

    def append_result(self, result: Any) -> int:
        """Append all returned candidates from one discovery result."""
        records = [self._candidate_record(result, candidate) for candidate in getattr(result, "candidates", [])]
        return self.append_records(records)

    def append_records(self, records: Iterable[Dict[str, Any]]) -> int:
        """Append discovery signal records into SQLite."""
        self._import_legacy_jsonl_if_needed()
        return self._append_records(records, ensure_legacy_imported=False)

    def load_recent(
        self,
        *,
        days: int = 30,
        limit: int = 5000,
        code: Optional[str] = None,
        actionable_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """Load recent signal rows from newest to oldest."""
        self._import_legacy_jsonl_if_needed()
        cutoff = datetime.now() - timedelta(days=max(1, int(days or 30)))

        with self._db.session_scope() as session:
            stmt = select(DiscoverySignalSnapshot).where(DiscoverySignalSnapshot.generated_at >= cutoff)
            if code:
                stmt = stmt.where(DiscoverySignalSnapshot.code == str(code))
            if actionable_only:
                stmt = stmt.where(DiscoverySignalSnapshot.decision_signal == "buy")
            stmt = stmt.order_by(desc(DiscoverySignalSnapshot.generated_at), desc(DiscoverySignalSnapshot.id))
            if limit > 0:
                stmt = stmt.limit(limit)
            rows = session.execute(stmt).scalars().all()
            return [self._row_to_record(row) for row in rows]

    def load_all(self) -> List[Dict[str, Any]]:
        """Load every stored snapshot row."""
        self._import_legacy_jsonl_if_needed()
        with self._db.session_scope() as session:
            rows = session.execute(
                select(DiscoverySignalSnapshot).order_by(
                    desc(DiscoverySignalSnapshot.generated_at),
                    desc(DiscoverySignalSnapshot.id),
                )
            ).scalars().all()
            return [self._row_to_record(row) for row in rows]

    def _append_records(
        self,
        records: Iterable[Dict[str, Any]],
        *,
        ensure_legacy_imported: bool,
    ) -> int:
        """Append normalized records and skip already-imported signal keys."""
        if ensure_legacy_imported:
            self._import_legacy_jsonl_if_needed()

        normalized_rows = [self._normalize_record(record) for record in records if record]
        normalized_rows = [record for record in normalized_rows if record]
        if not normalized_rows:
            return 0

        payloads = [self._model_to_insert_values(self._record_to_model(record)) for record in normalized_rows]
        if not payloads:
            return 0

        with self._lock:
            with self._db.session_scope() as session:
                signal_keys = [str(payload.get("signal_key") or "") for payload in payloads if payload.get("signal_key")]
                existing = set()
                if signal_keys:
                    existing = set(
                        session.execute(
                            select(DiscoverySignalSnapshot.signal_key).where(
                                DiscoverySignalSnapshot.signal_key.in_(signal_keys)
                            )
                        ).scalars()
                    )
                pending_payloads = [payload for payload in payloads if str(payload.get("signal_key") or "") not in existing]
                if not pending_payloads:
                    return 0
                result = session.execute(
                    insert(DiscoverySignalSnapshot).prefix_with("OR IGNORE"),
                    pending_payloads,
                )
                rowcount = getattr(result, "rowcount", None)
                if rowcount is None:
                    return len(pending_payloads)
                return max(0, int(rowcount))

    def _import_legacy_jsonl_if_needed(self) -> None:
        """Import legacy JSONL rows once per file modification time."""
        if self.legacy_path is None or not self.legacy_path.exists():
            return

        try:
            mtime = self.legacy_path.stat().st_mtime
        except OSError as exc:
            logger.warning("Failed to stat legacy discovery snapshot store %s: %s", self.legacy_path, exc)
            return

        if self._legacy_loaded_mtime == mtime:
            return

        try:
            lines = self.legacy_path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            logger.warning("Failed to read legacy discovery snapshot store %s: %s", self.legacy_path, exc)
            return

        rows: List[Dict[str, Any]] = []
        for line in lines:
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                rows.append(payload)

        if rows:
            inserted = self._append_records(rows, ensure_legacy_imported=False)
            logger.info(
                "Imported %s legacy discovery snapshots from %s into SQLite",
                inserted,
                self.legacy_path,
            )
        self._legacy_loaded_mtime = mtime

    def _candidate_record(self, result: Any, candidate: Any) -> Dict[str, Any]:
        """Convert one candidate to a durable signal snapshot record."""
        plan = getattr(candidate, "trade_plan", None)
        triggers = list(getattr(candidate, "triggers", []) or [])
        generated_at = self._parse_datetime(getattr(result, "generated_at", datetime.now())) or datetime.now()
        news_ids = [str(getattr(trigger, "news_id", "")) for trigger in triggers if getattr(trigger, "news_id", "")]
        signal_version = str(
            getattr(candidate, "signal_version", "")
            or getattr(result, "signal_version", "")
            or self.DEFAULT_SIGNAL_VERSION
        )
        features = dict(getattr(candidate, "features", {}) or {})

        record = {
            "schema_version": self.SCHEMA_VERSION,
            "signal_version": signal_version,
            "generated_at": generated_at.isoformat(),
            "source": getattr(result, "source", ""),
            "feed_mode": getattr(result, "feed_mode", ""),
            "code": getattr(candidate, "code", ""),
            "name": getattr(candidate, "name", ""),
            "score": getattr(candidate, "score", None),
            "raw_score": getattr(candidate, "raw_score", None),
            "confidence": getattr(candidate, "confidence", None),
            "sentiment": getattr(candidate, "sentiment", ""),
            "action": getattr(candidate, "action", ""),
            "mapping_source": getattr(candidate, "mapping_source", "unknown"),
            "mapping_confidence": getattr(candidate, "mapping_confidence", 0.0),
            "mapping_counts": dict(getattr(candidate, "mapping_counts", {}) or {}),
            "sectors": list(getattr(candidate, "sectors", []) or []),
            "event_types": list(getattr(candidate, "event_types", []) or []),
            "news_ids": news_ids,
            "triggers": [self._trigger_record(trigger) for trigger in triggers],
            "quote": {
                "price": getattr(candidate, "price", None),
                "change_pct": getattr(candidate, "change_pct", None),
                "volume_ratio": getattr(candidate, "volume_ratio", None),
                "turnover_rate": getattr(candidate, "turnover_rate", None),
                "open_price": getattr(candidate, "open_price", None),
                "high": getattr(candidate, "high", None),
                "low": getattr(candidate, "low", None),
                "pre_close": getattr(candidate, "pre_close", None),
            },
            "technical_context": dict(getattr(candidate, "technical_context", {}) or {}),
            "market_filter": dict(getattr(candidate, "market_filter", {}) or {}),
            "risk_flags": list(getattr(candidate, "risk_flags", []) or []),
            "features": features,
            "rule_id": getattr(plan, "rule_id", None) if plan else None,
            "entry_signal": getattr(plan, "entry_signal", None) if plan else None,
            "entry_label": getattr(plan, "entry_label", None) if plan else None,
            "backtest_signal": getattr(plan, "backtest_signal", None) if plan else None,
            "decision_signal": getattr(plan, "decision_signal", None) if plan else None,
            "decision_label": getattr(plan, "decision_label", None) if plan else None,
            "is_actionable": getattr(plan, "is_actionable", False) if plan else False,
            "planned_entry_price": getattr(plan, "planned_entry_price", None) if plan else None,
            "current_price": getattr(plan, "current_price", None) if plan else None,
            "entry_low": getattr(plan, "entry_low", None) if plan else None,
            "entry_high": getattr(plan, "entry_high", None) if plan else None,
            "trigger_price": getattr(plan, "trigger_price", None) if plan else None,
            "stop_loss": getattr(plan, "stop_loss", None) if plan else None,
            "take_profit": getattr(plan, "take_profit", None) if plan else None,
            "risk_reward": getattr(plan, "risk_reward", None) if plan else None,
            "position_pct": getattr(plan, "position_pct", 0) if plan else 0,
            "valid_for_days": getattr(plan, "valid_for_days", 1) if plan else 1,
            "invalid_reason": getattr(plan, "invalid_reason", None) if plan else None,
            "decision_reason": getattr(plan, "decision_reason", "") if plan else "",
            "notes": list(getattr(plan, "notes", []) or []) if plan else [],
        }
        record["signal_key"] = self._build_signal_key(record)
        return record

    @staticmethod
    def _trigger_record(trigger: Any) -> Dict[str, Any]:
        """Convert one trigger to JSON-compatible data."""
        return {
            "news_id": getattr(trigger, "news_id", ""),
            "title": getattr(trigger, "title", ""),
            "released_at": DiscoverySignalSnapshotStore._isoformat(getattr(trigger, "released_at", None)),
            "event_type": getattr(trigger, "event_type", ""),
            "sentiment": getattr(trigger, "sentiment", ""),
            "reason": getattr(trigger, "reason", ""),
            "weight": getattr(trigger, "weight", None),
            "url": getattr(trigger, "url", ""),
            "mapping_source": getattr(trigger, "mapping_source", "unknown"),
            "mapping_confidence": getattr(trigger, "mapping_confidence", 0.0),
        }

    def _normalize_record(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize legacy/live rows into one stable schema."""
        generated_at = self._parse_datetime(record.get("generated_at")) or datetime.now()
        normalized = dict(record)
        normalized["schema_version"] = int(record.get("schema_version") or self.SCHEMA_VERSION)
        normalized["signal_version"] = str(record.get("signal_version") or self.DEFAULT_SIGNAL_VERSION)
        normalized["generated_at"] = generated_at.isoformat()
        normalized["source"] = str(record.get("source") or "")
        normalized["feed_mode"] = str(record.get("feed_mode") or "")
        normalized["code"] = str(record.get("code") or "")
        normalized["name"] = str(record.get("name") or "")
        normalized["mapping_source"] = str(record.get("mapping_source") or "unknown")
        normalized["mapping_confidence"] = self._float_or_none(record.get("mapping_confidence"))
        normalized["mapping_counts"] = dict(record.get("mapping_counts") or {})
        normalized["sectors"] = list(record.get("sectors") or [])
        normalized["event_types"] = list(record.get("event_types") or [])
        normalized["news_ids"] = [str(item) for item in list(record.get("news_ids") or []) if str(item)]
        normalized["triggers"] = list(record.get("triggers") or [])
        normalized["quote"] = dict(record.get("quote") or {})
        normalized["technical_context"] = dict(record.get("technical_context") or {})
        normalized["market_filter"] = dict(record.get("market_filter") or {})
        normalized["risk_flags"] = list(record.get("risk_flags") or [])
        normalized["features"] = dict(record.get("features") or self._default_features(record))
        normalized["notes"] = list(record.get("notes") or [])
        normalized["signal_key"] = str(record.get("signal_key") or self._build_signal_key(normalized))
        return normalized

    def _record_to_model(self, record: Dict[str, Any]) -> DiscoverySignalSnapshot:
        """Convert one normalized record into an ORM row."""
        generated_at = self._parse_datetime(record.get("generated_at")) or datetime.now()
        return DiscoverySignalSnapshot(
            signal_key=str(record["signal_key"]),
            signal_version=str(record.get("signal_version") or self.DEFAULT_SIGNAL_VERSION),
            generated_at=generated_at,
            generated_date=generated_at.date(),
            source=str(record.get("source") or ""),
            feed_mode=str(record.get("feed_mode") or ""),
            code=str(record.get("code") or ""),
            name=str(record.get("name") or ""),
            score=self._float_or_none(record.get("score")),
            raw_score=self._float_or_none(record.get("raw_score")),
            confidence=self._float_or_none(record.get("confidence")),
            sentiment=str(record.get("sentiment") or ""),
            action=str(record.get("action") or ""),
            mapping_source=str(record.get("mapping_source") or "unknown"),
            mapping_confidence=self._float_or_none(record.get("mapping_confidence")),
            mapping_counts_json=self._dump_json(record.get("mapping_counts")),
            sectors_json=self._dump_json(record.get("sectors")),
            event_types_json=self._dump_json(record.get("event_types")),
            news_ids_json=self._dump_json(record.get("news_ids")),
            triggers_json=self._dump_json(record.get("triggers")),
            quote_json=self._dump_json(record.get("quote")),
            technical_context_json=self._dump_json(record.get("technical_context")),
            market_filter_json=self._dump_json(record.get("market_filter")),
            risk_flags_json=self._dump_json(record.get("risk_flags")),
            features_json=self._dump_json(record.get("features")),
            rule_id=self._string_or_none(record.get("rule_id")),
            entry_signal=self._string_or_none(record.get("entry_signal")),
            entry_label=self._string_or_none(record.get("entry_label")),
            backtest_signal=self._string_or_none(record.get("backtest_signal")),
            decision_signal=self._string_or_none(record.get("decision_signal")),
            decision_label=self._string_or_none(record.get("decision_label")),
            is_actionable=bool(record.get("is_actionable")),
            planned_entry_price=self._float_or_none(record.get("planned_entry_price")),
            current_price=self._float_or_none(record.get("current_price")),
            entry_low=self._float_or_none(record.get("entry_low")),
            entry_high=self._float_or_none(record.get("entry_high")),
            trigger_price=self._float_or_none(record.get("trigger_price")),
            stop_loss=self._float_or_none(record.get("stop_loss")),
            take_profit=self._float_or_none(record.get("take_profit")),
            risk_reward=self._float_or_none(record.get("risk_reward")),
            position_pct=int(record.get("position_pct") or 0),
            valid_for_days=max(1, int(record.get("valid_for_days") or 1)),
            invalid_reason=self._string_or_none(record.get("invalid_reason")),
            decision_reason=str(record.get("decision_reason") or ""),
            notes_json=self._dump_json(record.get("notes")),
        )

    @staticmethod
    def _model_to_insert_values(model: DiscoverySignalSnapshot) -> Dict[str, Any]:
        """Convert an ORM row object into a plain insert payload."""
        return {
            column.name: getattr(model, column.name)
            for column in DiscoverySignalSnapshot.__table__.columns
            if column.name != "id"
        }

    def _row_to_record(self, row: DiscoverySignalSnapshot) -> Dict[str, Any]:
        """Convert one ORM row back into a JSON-compatible record."""
        return {
            "schema_version": self.SCHEMA_VERSION,
            "signal_key": row.signal_key,
            "signal_version": row.signal_version,
            "generated_at": self._isoformat(row.generated_at),
            "source": row.source,
            "feed_mode": row.feed_mode,
            "code": row.code,
            "name": row.name,
            "score": row.score,
            "raw_score": row.raw_score,
            "confidence": row.confidence,
            "sentiment": row.sentiment,
            "action": row.action,
            "mapping_source": row.mapping_source or "unknown",
            "mapping_confidence": row.mapping_confidence,
            "mapping_counts": self._load_json_object(row.mapping_counts_json),
            "sectors": self._load_json_list(row.sectors_json),
            "event_types": self._load_json_list(row.event_types_json),
            "news_ids": self._load_json_list(row.news_ids_json),
            "triggers": self._load_json_list(row.triggers_json),
            "quote": self._load_json_object(row.quote_json),
            "technical_context": self._load_json_object(row.technical_context_json),
            "market_filter": self._load_json_object(row.market_filter_json),
            "risk_flags": self._load_json_list(row.risk_flags_json),
            "features": self._load_json_object(row.features_json),
            "rule_id": row.rule_id,
            "entry_signal": row.entry_signal,
            "entry_label": row.entry_label,
            "backtest_signal": row.backtest_signal,
            "decision_signal": row.decision_signal,
            "decision_label": row.decision_label,
            "is_actionable": bool(row.is_actionable),
            "planned_entry_price": row.planned_entry_price,
            "current_price": row.current_price,
            "entry_low": row.entry_low,
            "entry_high": row.entry_high,
            "trigger_price": row.trigger_price,
            "stop_loss": row.stop_loss,
            "take_profit": row.take_profit,
            "risk_reward": row.risk_reward,
            "position_pct": row.position_pct or 0,
            "valid_for_days": row.valid_for_days or 1,
            "invalid_reason": row.invalid_reason,
            "decision_reason": row.decision_reason or "",
            "notes": self._load_json_list(row.notes_json),
        }

    def _default_features(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """Build a minimal feature snapshot for legacy JSONL rows."""
        return {
            "score": self._float_or_none(record.get("score")),
            "raw_score": self._float_or_none(record.get("raw_score")),
            "mapping_source": str(record.get("mapping_source") or "unknown"),
            "mapping_confidence": self._float_or_none(record.get("mapping_confidence")),
            "event_types": list(record.get("event_types") or []),
            "sentiment": str(record.get("sentiment") or ""),
            "technical_context": dict(record.get("technical_context") or {}),
            "market_filter": dict(record.get("market_filter") or {}),
            "risk_flags": list(record.get("risk_flags") or []),
        }

    @classmethod
    def _build_signal_key(cls, record: Dict[str, Any]) -> str:
        """Build a stable dedupe key for one signal snapshot."""
        base = {
            "signal_version": str(record.get("signal_version") or cls.DEFAULT_SIGNAL_VERSION),
            "generated_at": str(record.get("generated_at") or ""),
            "code": str(record.get("code") or ""),
            "rule_id": str(record.get("rule_id") or ""),
            "entry_signal": str(record.get("entry_signal") or ""),
            "decision_signal": str(record.get("decision_signal") or ""),
            "news_ids": list(record.get("news_ids") or []),
        }
        digest = hashlib.sha1(
            json.dumps(base, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return digest

    @staticmethod
    def _dump_json(value: Any) -> str:
        """Serialize one JSON field."""
        return json.dumps(value if value is not None else {}, ensure_ascii=False, sort_keys=True)

    @staticmethod
    def _load_json_object(payload: Optional[str]) -> Dict[str, Any]:
        """Parse a JSON object field."""
        if not payload:
            return {}
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            return {}
        return dict(data) if isinstance(data, dict) else {}

    @staticmethod
    def _load_json_list(payload: Optional[str]) -> List[Any]:
        """Parse a JSON array field."""
        if not payload:
            return []
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            return []
        return list(data) if isinstance(data, list) else []

    @staticmethod
    def _isoformat(value: Any) -> Optional[str]:
        """Return an ISO timestamp if possible."""
        if value is None:
            return None
        if hasattr(value, "isoformat"):
            return value.isoformat()
        return str(value)

    @staticmethod
    def _parse_datetime(value: Any) -> Optional[datetime]:
        """Parse an ISO timestamp."""
        if not value:
            return None
        if isinstance(value, datetime):
            return value
        try:
            return datetime.fromisoformat(str(value))
        except ValueError:
            return None

    @staticmethod
    def _float_or_none(value: Any) -> Optional[float]:
        """Return a float or None."""
        if value is None:
            return None
        try:
            result = float(value)
        except (TypeError, ValueError):
            return None
        return result

    @staticmethod
    def _string_or_none(value: Any) -> Optional[str]:
        """Return a stripped string or None."""
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @property
    def _db(self) -> DatabaseManager:
        """Return a live database manager lazily."""
        return self.db or DatabaseManager.get_instance()
