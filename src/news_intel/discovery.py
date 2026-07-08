# -*- coding: utf-8 -*-
"""News-driven stock discovery service."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import logging
import math
import random
import re
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from data_provider.base import DataFetcherManager
from data_provider.realtime_types import RealtimeSource, UnifiedRealtimeQuote, safe_float, safe_int
from src.config import Config, get_config
from src.news_intel.data_quality_audit import DataQualityAuditService, DiscoveryAuditAccumulator
from src.news_intel.fastbull_client import FastBullExpressClient, FastBullNewsItem
from src.news_intel.fastbull_store import FastBullNewsStore
from src.news_intel.discovery_snapshot_store import DiscoverySignalSnapshotStore
from src.news_intel.knowledge_base import KnowledgeBase

logger = logging.getLogger(__name__)


@dataclass
class DiscoveryNews:
    """News item returned by the discovery API."""

    news_id: str
    title: str
    released_at: datetime
    source: str
    url: str
    tags: List[str] = field(default_factory=list)
    important: bool = False
    event_type: str = "other"
    sentiment: str = "neutral"
    industries: List[str] = field(default_factory=list)


@dataclass
class CandidateTrigger:
    """One news trigger contributing to a candidate stock."""

    news_id: str
    title: str
    released_at: datetime
    event_type: str
    sentiment: str
    reason: str
    weight: float
    url: str
    mapping_source: str = "unknown"
    mapping_confidence: float = 0.0


@dataclass
class TradePlan:
    """Deterministic trade plan generated for backtesting and display."""

    entry_signal: str
    entry_label: str
    rule_id: str
    backtest_signal: str
    decision_signal: str = "wait"
    decision_label: str = "等"
    decision_reason: str = ""
    is_actionable: bool = False
    planned_entry_price: Optional[float] = None
    current_price: Optional[float] = None
    entry_low: Optional[float] = None
    entry_high: Optional[float] = None
    trigger_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    risk_reward: Optional[float] = None
    position_pct: int = 0
    valid_for_days: int = 1
    time_stop_days: int = 5
    exit_rule_id: str = ""
    signal_invalidation_rule: Optional[str] = None
    signal_invalidation_price: Optional[float] = None
    weak_market_action: str = "normal"
    weak_market_position_pct: int = 0
    add_on_rule: Optional[str] = None
    add_on_trigger_price: Optional[float] = None
    add_on_position_pct: int = 0
    invalid_reason: Optional[str] = None
    notes: List[str] = field(default_factory=list)


@dataclass
class DiscoveryCandidate:
    """Ranked stock candidate produced from news flow."""

    code: str
    name: str
    score: float
    raw_score: float
    sentiment: str
    action: str
    confidence: float
    reason: str
    sectors: List[str] = field(default_factory=list)
    event_types: List[str] = field(default_factory=list)
    triggers: List[CandidateTrigger] = field(default_factory=list)
    price: Optional[float] = None
    change_pct: Optional[float] = None
    volume_ratio: Optional[float] = None
    turnover_rate: Optional[float] = None
    open_price: Optional[float] = None
    high: Optional[float] = None
    low: Optional[float] = None
    pre_close: Optional[float] = None
    risk_flags: List[str] = field(default_factory=list)
    mapping_source: str = "unknown"
    mapping_confidence: float = 0.0
    mapping_counts: Dict[str, int] = field(default_factory=dict)
    technical_context: Dict[str, Any] = field(default_factory=dict)
    market_filter: Dict[str, Any] = field(default_factory=dict)
    signal_version: str = ""
    features: Dict[str, Any] = field(default_factory=dict)
    trade_plan: Optional[TradePlan] = None


@dataclass
class DiscoveryResult:
    """Complete news-driven discovery result."""

    generated_at: datetime
    source: str
    feed_mode: str
    news_count: int
    total_news_count: int
    candidate_count: int
    next_timestamp: Optional[int]
    candidates: List[DiscoveryCandidate]
    news: List[DiscoveryNews]
    warnings: List[str] = field(default_factory=list)
    signal_version: str = ""


@dataclass(frozen=True)
class StockRef:
    """A lightweight stock reference used for name matching."""

    code: str
    name: str
    source: str
    weight: float = 1.0


@dataclass(frozen=True)
class EventProfile:
    """Rule-based classification result for one news item."""

    event_type: str
    sentiment: str
    base_score: float
    risk: bool = False


@dataclass(frozen=True)
class StockMapping:
    """A stock mapping with confidence metadata."""

    ref: StockRef
    reason: str
    weight: float
    source: str
    confidence: float


class NewsDrivenDiscoveryService:
    """Discover candidate stocks from a high-frequency news feed."""

    SIGNAL_VERSION = "discovery_signal_v3"
    SCORE_NORMALIZATION_HALF_LIFE = 50.0
    FOCUS_SCORE_THRESHOLD = 70.0
    OBSERVE_SCORE_THRESHOLD = 40.0
    BUY_SCORE_THRESHOLD = 68.0
    CONCEPT_BUY_SCORE_THRESHOLD = 80.0
    INDUSTRY_BUY_SCORE_THRESHOLD = 74.0
    MIN_BUY_RISK_REWARD = 1.2
    CONCEPT_MIN_BUY_RISK_REWARD = 1.5
    BREAKOUT_SIGNAL_VALID_DAYS = 2
    BREAKOUT_TIME_STOP_DAYS = 5
    ZONE_SIGNAL_VALID_DAYS = 3
    ZONE_TIME_STOP_DAYS = 7
    PULLBACK_SIGNAL_VALID_DAYS = 3
    PULLBACK_TIME_STOP_DAYS = 6
    TECHNICAL_CACHE_SECONDS = 900.0
    SECTOR_CACHE_SECONDS = 300.0
    MARKET_INDEX_CODE = "000001"
    MAPPING_PRIORITY: Dict[str, int] = {
        "direct_stock": 4,
        "direct_prefix": 3,
        "industry": 2,
        "concept": 1,
        "unknown": 0,
    }
    MAPPING_CONFIDENCE: Dict[str, float] = {
        "direct_stock": 1.0,
        "direct_prefix": 0.9,
        "industry": 0.65,
        "concept": 0.45,
        "unknown": 0.0,
    }
    _technical_context_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
    _sector_rankings_cache: Optional[Tuple[float, List[Dict[str, Any]], List[Dict[str, Any]]]] = None
    _market_context_cache: Optional[Tuple[float, Dict[str, Any]]] = None

    POSITIVE_PATTERNS: Sequence[Tuple[str, str, float]] = (
        ("order", "中标|签订|订单|合同|采购|供应|交付", 12.0),
        ("earnings", "业绩预增|净利润增长|同比增长|扭亏|盈利|上调预期", 11.0),
        ("policy", "支持|补贴|减税|政策|规划|实施方案|指导意见|鼓励", 10.0),
        ("price_up", "涨价|提价|价格.*上调|上调.*价格|供给收缩|减产|库存下降", 10.0),
        ("market_strength", "走强|上涨|涨超|涨近|盘前走强", 5.0),
        ("buyback", "回购|增持|分红|股权激励", 8.0),
        ("breakthrough", "突破|获批|创新|首个|国产替代|投产", 9.0),
        ("ma", "并购|重组|收购|注入|战略合作", 8.0),
    )
    NEGATIVE_PATTERNS: Sequence[Tuple[str, str, float]] = (
        ("risk", "问询函|监管|调查|处罚|立案|违规|诉讼|仲裁|退市|风险警示", -12.0),
        ("earnings_down", "业绩预减|亏损|净利润下降|同比下降|下修预期", -11.0),
        ("selloff", "减持|解禁|质押|被动减持|清仓", -8.0),
        ("accident", "停产|事故|召回|违约|债务逾期", -10.0),
    )
    NEUTRAL_PATTERNS: Sequence[Tuple[str, str, float]] = (
        ("macro", "PMI|CPI|PPI|利率|美元|美联储|央行|汇率", 2.0),
        ("market", "上证|深证|创业板|科创|指数|收盘|开盘", 1.0),
    )

    CONCEPT_MAPPING: Dict[str, Dict[str, Any]] = {
        "AI算力": {
            "keywords": ["人工智能", "AI", "大模型", "算力", "数据中心", "服务器", "液冷", "光模块", "GPU"],
            "stocks": [
                {"code": "603019", "name": "中科曙光", "weight": 0.9},
                {"code": "000977", "name": "浪潮信息", "weight": 0.9},
                {"code": "300502", "name": "新易盛", "weight": 0.8},
                {"code": "300308", "name": "中际旭创", "weight": 0.8},
            ],
        },
        "有色金属": {
            "keywords": ["铝", "铜", "锌", "镍", "锂", "稀土", "金属", "LME", "矿业"],
            "stocks": [
                {"code": "601600", "name": "中国铝业", "weight": 0.9},
                {"code": "600362", "name": "江西铜业", "weight": 0.8},
                {"code": "603993", "name": "洛阳钼业", "weight": 0.8},
                {"code": "000933", "name": "神火股份", "weight": 0.7},
            ],
        },
        "能源化工": {
            "keywords": ["原油", "WTI", "布伦特", "天然气", "煤炭", "化工", "炼化"],
            "stocks": [
                {"code": "601857", "name": "中国石油", "weight": 0.8},
                {"code": "600028", "name": "中国石化", "weight": 0.8},
                {"code": "600938", "name": "中国海油", "weight": 0.8},
                {"code": "601225", "name": "陕西煤业", "weight": 0.7},
            ],
        },
        "地产链": {
            "keywords": ["房地产", "楼市", "住房", "住宅", "地产", "城中村", "物业"],
            "stocks": [
                {"code": "000002", "name": "万科A", "weight": 0.8},
                {"code": "600048", "name": "保利发展", "weight": 0.8},
                {"code": "001979", "name": "招商蛇口", "weight": 0.7},
                {"code": "000069", "name": "华侨城A", "weight": 0.6},
            ],
        },
        "军工": {
            "keywords": ["导弹", "军工", "舰艇", "卫星", "航天", "国防", "无人机"],
            "stocks": [
                {"code": "600760", "name": "中航沈飞", "weight": 0.8},
                {"code": "000768", "name": "中航西飞", "weight": 0.8},
                {"code": "600893", "name": "航发动力", "weight": 0.7},
            ],
        },
    }

    def __init__(
        self,
        config: Optional[Config] = None,
        fastbull_client: Optional[FastBullExpressClient] = None,
        fetcher_manager: Optional[DataFetcherManager] = None,
        news_store: Optional[FastBullNewsStore] = None,
    ) -> None:
        self.config = config or get_config()
        self.fastbull_client = fastbull_client or FastBullExpressClient(
            locale=getattr(self.config, "news_discovery_fastbull_locale", "cn"),
            timeout=getattr(self.config, "news_discovery_fastbull_timeout", 12.0),
        )
        self.fetcher_manager = fetcher_manager
        self.knowledge_base = KnowledgeBase()
        self._prefix_ref_cache: Dict[str, Optional[StockRef]] = {}
        self.news_store = news_store or FastBullNewsStore(
            getattr(self.config, "news_discovery_cache_path", "data/news/fastbull_express_news.json"),
            retention_days=getattr(self.config, "news_discovery_retention_days", 7),
        )
        self.snapshot_store = DiscoverySignalSnapshotStore(
            getattr(self.config, "news_discovery_snapshot_path", "data/news/discovery_signal_snapshots.jsonl")
        )
        self.data_quality_audit_service = DataQualityAuditService()

    def discover(
        self,
        *,
        limit: int = 0,
        top_n: int = 20,
        feed_mode: str = "all",
        include_market: bool = True,
        timestamp: Optional[int] = None,
    ) -> DiscoveryResult:
        """Run the news-to-candidate discovery pipeline."""
        warnings: List[str] = []
        audit = DiscoveryAuditAccumulator()
        raw_news, total_news_count, next_timestamp, source = self._load_news_for_discovery(
            limit=limit,
            feed_mode=feed_mode,
            timestamp=timestamp,
            warnings=warnings,
            audit=audit,
        )
        logger.info("FastBull discovery loaded %s news items from %s", len(raw_news), source)

        stock_refs = self._fallback_stock_refs()

        candidate_map: Dict[str, DiscoveryCandidate] = {}
        normalized_news: List[DiscoveryNews] = []
        for item in raw_news:
            event = self._classify_event(item.title)
            industries = self._match_industries(item.title)
            normalized_news.append(
                DiscoveryNews(
                    news_id=item.news_id,
                    title=item.title,
                    released_at=item.released_at,
                    source="FastBull",
                    url=item.url,
                    tags=item.tags,
                    important=item.important,
                    event_type=event.event_type,
                    sentiment=event.sentiment,
                    industries=industries,
                )
            )

            for mapping in self._map_news_to_stocks(
                item,
                industries,
                stock_refs,
                allow_prefix_resolver=include_market,
            ):
                self._upsert_candidate(
                    candidate_map=candidate_map,
                    ref=mapping.ref,
                    item=item,
                    event=event,
                    reason=mapping.reason,
                    mapping_weight=mapping.weight,
                    mapping_source=mapping.source,
                    mapping_confidence=mapping.confidence,
                    quote=None,
                    sectors=industries,
                )

        candidates = list(candidate_map.values())
        candidate_limit = max(1, min(top_n, 100))
        if include_market:
            enrichment_limit = min(len(candidates), max(candidate_limit, min(100, max(candidate_limit * 4, 20))))
            self._enrich_candidates_with_realtime_quotes(
                candidates,
                limit=enrichment_limit,
                fallback_limit=candidate_limit,
                warnings=warnings,
                audit=audit,
            )
            if bool(getattr(self.config, "news_discovery_technical_filter_enabled", True)):
                technical_limit = int(getattr(self.config, "news_discovery_technical_top_n", 20) or 20)
                self._enrich_candidates_with_market_filters(
                    candidates,
                    limit=min(len(candidates), max(candidate_limit, min(technical_limit, 100))),
                    warnings=warnings,
                    audit=audit,
                )

        for candidate in candidates:
            self._finalize_candidate(candidate)

        candidates.sort(key=lambda c: c.score, reverse=True)
        top_candidates = candidates[:candidate_limit]
        generated_at = datetime.now()

        result = DiscoveryResult(
            generated_at=generated_at,
            source=source,
            feed_mode=feed_mode,
            news_count=len(normalized_news),
            total_news_count=total_news_count,
            candidate_count=len(top_candidates),
            next_timestamp=next_timestamp,
            signal_version=self.SIGNAL_VERSION,
            candidates=top_candidates,
            news=normalized_news,
            warnings=warnings,
        )
        if bool(getattr(self.config, "news_discovery_snapshot_enabled", False)):
            try:
                self.snapshot_store.append_result(result)
            except Exception as exc:
                logger.warning("Discovery signal snapshot write failed: %s", exc)
                result.warnings.append(f"Discovery snapshot write failed: {exc}")
        if bool(getattr(self.config, "news_discovery_data_quality_enabled", False)):
            try:
                audit.flush(self.data_quality_audit_service)
            except Exception as exc:
                logger.warning("Discovery data-quality audit write failed: %s", exc)
                result.warnings.append(f"Discovery data-quality audit write failed: {exc}")
        return result

    def _load_news_for_discovery(
        self,
        *,
        limit: int,
        feed_mode: str,
        timestamp: Optional[int],
        warnings: List[str],
        audit: Optional[DiscoveryAuditAccumulator],
    ) -> Tuple[List[FastBullNewsItem], int, Optional[int], str]:
        """Load news from the local cache, seeding it once when empty."""
        cache_enabled = bool(getattr(self.config, "news_discovery_cache_enabled", False))
        retention_days = int(getattr(self.config, "news_discovery_retention_days", 7))
        scan_limit = max(0, int(limit or 0))
        fetch_limit = int(getattr(self.config, "news_discovery_fastbull_page_size", 100) or 100)
        fetch_limit = max(1, min(fetch_limit, 100))

        if cache_enabled and timestamp is None:
            cached_all = self.news_store.load_recent_all(days=retention_days)
            if cached_all:
                scan_items = cached_all if scan_limit <= 0 else cached_all[:scan_limit]
                if audit is not None:
                    audit.record_news_batch(scan_items, provider="fastbull_cache")
                return scan_items, len(cached_all), None, "fastbull_cache"

            warnings.append("Local FastBull cache was empty; fetched one page to seed it")
            try:
                bundle = self.fastbull_client.fetch_bundle(limit=fetch_limit, feed_mode=feed_mode)
            except Exception:
                if audit is not None:
                    audit.record_news_failure(provider="fastbull_live_seed")
                raise
            self.news_store.merge_bundle(bundle)
            total_count = self.news_store.count_recent(days=retention_days)
            if audit is not None:
                audit.record_news_batch(bundle.items, provider="fastbull_live_seed")
            return bundle.items, total_count, bundle.timestamp, "fastbull_live_seed"

        try:
            bundle = self.fastbull_client.fetch_bundle(
                limit=scan_limit or fetch_limit,
                timestamp=timestamp,
                feed_mode=feed_mode,
            )
        except Exception:
            if audit is not None:
                audit.record_news_failure(provider="fastbull_live")
            raise
        if audit is not None:
            audit.record_news_batch(bundle.items, provider="fastbull_live")
        return bundle.items, len(bundle.items), bundle.timestamp, "fastbull_live"

    def _build_stock_refs(self, quotes: Iterable[UnifiedRealtimeQuote]) -> List[StockRef]:
        """Build stock references from full-market quotes."""
        refs: List[StockRef] = []
        seen = set()
        for quote in quotes:
            code = (quote.code or "").strip()
            name = (quote.name or "").strip()
            if not code or not name or code in seen:
                continue
            if "ST" in name.upper() or "*" in name:
                continue
            refs.append(StockRef(code=code, name=name, source="market", weight=1.0))
            seen.add(code)
        return refs

    def _enrich_candidates_with_realtime_quotes(
        self,
        candidates: Sequence[DiscoveryCandidate],
        *,
        limit: int,
        fallback_limit: int,
        warnings: List[str],
        audit: Optional[DiscoveryAuditAccumulator],
    ) -> None:
        """Enrich the highest-ranked candidates with per-code realtime quotes."""
        if not candidates:
            return

        try:
            fetcher_manager = self.fetcher_manager or DataFetcherManager()
            self.fetcher_manager = fetcher_manager
        except Exception as exc:
            message = f"Market confirmation unavailable: {exc}"
            logger.warning(message)
            warnings.append(message)
            return

        enriched = 0
        failed = 0
        ranked_candidates = sorted(candidates, key=lambda c: c.score, reverse=True)[:limit]
        batched_quotes = (
            self._fetch_tencent_realtime_quotes([candidate.code for candidate in ranked_candidates])
            if isinstance(fetcher_manager, DataFetcherManager)
            else {}
        )
        for index, candidate in enumerate(ranked_candidates):
            try:
                quote = batched_quotes.get(candidate.code)
                if quote is None and index < fallback_limit:
                    quote = fetcher_manager.get_realtime_quote(candidate.code)
            except Exception as exc:
                failed += 1
                if audit is not None:
                    audit.record_quote_result(candidate=candidate, quote=None, failed=True)
                logger.warning("Realtime quote failed for %s: %s", candidate.code, exc)
                continue

            if quote is None or not quote.has_basic_data():
                failed += 1
                if audit is not None:
                    audit.record_quote_result(candidate=candidate, quote=quote, failed=False)
                logger.debug("Realtime quote empty for %s", candidate.code)
                continue

            self._apply_quote_confirmation(candidate, quote)
            if audit is not None:
                audit.record_quote_result(candidate=candidate, quote=quote, failed=False)
            enriched += 1

        if enriched == 0:
            warnings.append("Market confirmation returned no candidate quotes; quote fields may be empty")
        elif failed:
            warnings.append(f"Market confirmation filled {enriched} candidate quotes; {failed} candidates failed")

        logger.info(
            "Realtime market confirmation enriched %s/%s discovery candidates",
            enriched,
            len(ranked_candidates),
        )

    def _enrich_candidates_with_market_filters(
        self,
        candidates: Sequence[DiscoveryCandidate],
        *,
        limit: int,
        warnings: List[str],
        audit: Optional[DiscoveryAuditAccumulator],
    ) -> None:
        """Attach cached technical and market-filter context to top candidates."""
        if not candidates:
            return

        try:
            fetcher_manager = self.fetcher_manager or DataFetcherManager()
            self.fetcher_manager = fetcher_manager
        except Exception as exc:
            warnings.append(f"Technical filter unavailable: {exc}")
            return

        market_context = self._get_market_context(fetcher_manager)
        top_sectors, bottom_sectors = self._get_sector_rankings(fetcher_manager)
        ranked_candidates = sorted(candidates, key=lambda c: c.score, reverse=True)[: max(1, limit)]

        enriched = 0
        for candidate in ranked_candidates:
            candidate.technical_context = self._get_candidate_technical_context(fetcher_manager, candidate.code)
            if audit is not None:
                audit.record_daily_context(candidate=candidate, context=candidate.technical_context)
            candidate.market_filter = self._build_market_filter(
                candidate=candidate,
                market_context=market_context,
                top_sectors=top_sectors,
                bottom_sectors=bottom_sectors,
            )
            if candidate.technical_context:
                enriched += 1

        if enriched == 0:
            warnings.append("Technical filter returned no daily context; buy labels will stay conservative")

    def _get_candidate_technical_context(
        self,
        fetcher_manager: DataFetcherManager,
        code: str,
    ) -> Dict[str, Any]:
        """Return cached technical context for one stock."""
        cache_key = f"stock:{code}"
        cached = self._technical_context_cache.get(cache_key)
        now = time.monotonic()
        if cached and cached[0] > now:
            return dict(cached[1])

        try:
            df, source = fetcher_manager.get_daily_data(code, days=90)
            context = self._build_technical_context(df, source)
        except Exception as exc:
            logger.debug("Technical context unavailable for %s: %s", code, exc)
            context = {}

        self._technical_context_cache[cache_key] = (now + self.TECHNICAL_CACHE_SECONDS, dict(context))
        return context

    def _get_market_context(self, fetcher_manager: DataFetcherManager) -> Dict[str, Any]:
        """Return cached broad-market trend context."""
        now = time.monotonic()
        cached = self._market_context_cache
        if cached and cached[0] > now:
            return dict(cached[1])

        try:
            df, source = fetcher_manager.get_daily_data(self.MARKET_INDEX_CODE, days=60)
            context = self._build_technical_context(df, source)
            context["index_code"] = self.MARKET_INDEX_CODE
            context["market_score"] = context.get("trend_score")
            context["market_trend"] = context.get("trend_label")
        except Exception as exc:
            logger.debug("Market context unavailable: %s", exc)
            context = {}

        self.__class__._market_context_cache = (now + self.TECHNICAL_CACHE_SECONDS, dict(context))
        return context

    def _get_sector_rankings(
        self,
        fetcher_manager: DataFetcherManager,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Return cached sector rankings."""
        now = time.monotonic()
        cached = self.__class__._sector_rankings_cache
        if cached and cached[0] > now:
            return list(cached[1]), list(cached[2])

        top_sectors: List[Dict[str, Any]] = []
        bottom_sectors: List[Dict[str, Any]] = []
        try:
            result = fetcher_manager.get_sector_rankings(10)
            if result:
                top_raw, bottom_raw = result
                top_sectors = [dict(item) for item in top_raw]
                bottom_sectors = [dict(item) for item in bottom_raw]
        except Exception as exc:
            logger.debug("Sector rankings unavailable: %s", exc)

        self.__class__._sector_rankings_cache = (
            now + self.SECTOR_CACHE_SECONDS,
            list(top_sectors),
            list(bottom_sectors),
        )
        return top_sectors, bottom_sectors

    def _build_technical_context(self, df: Any, source: str) -> Dict[str, Any]:
        """Build MA, ATR, prior-high, and trend-position context from daily bars."""
        if df is None or getattr(df, "empty", True):
            return {}

        data = df.copy()
        if "date" in data.columns:
            data = data.sort_values("date")
        if len(data) < 5:
            return {}

        latest = data.iloc[-1]
        prev = data.iloc[-2] if len(data) >= 2 else latest
        close = self._positive_price(self._row_value(latest, "close"))
        if close is None:
            return {}

        ma5 = self._positive_price(self._row_value(latest, "ma5"))
        ma10 = self._positive_price(self._row_value(latest, "ma10"))
        ma20 = self._positive_price(self._row_value(latest, "ma20"))
        high = self._positive_price(self._row_value(latest, "high"))
        low = self._positive_price(self._row_value(latest, "low"))
        prev_close = self._positive_price(self._row_value(prev, "close"))
        pct_chg = self._float_or_none(self._row_value(latest, "pct_chg"))
        amount = self._float_or_none(self._row_value(latest, "amount"))
        daily_volume_ratio = self._float_or_none(self._row_value(latest, "volume_ratio"))
        prev_high_20 = self._rolling_previous_high(data)
        atr14 = self._calculate_atr(data, window=14)

        trend_score = self._technical_trend_score(close, ma5, ma10, ma20, prev_close)
        position_score = self._technical_position_score(close, ma5, ma20, prev_high_20)
        price_vs_ma5_pct = self._pct_distance(close, ma5)
        price_vs_ma20_pct = self._pct_distance(close, ma20)
        prev_high_distance_pct = self._pct_distance(close, prev_high_20)

        return {
            "data_source": source,
            "close": round(close, 2),
            "high": round(high, 2) if high is not None else None,
            "low": round(low, 2) if low is not None else None,
            "pct_chg": round(pct_chg, 2) if pct_chg is not None else None,
            "amount": round(amount, 2) if amount is not None else None,
            "ma5": round(ma5, 2) if ma5 is not None else None,
            "ma10": round(ma10, 2) if ma10 is not None else None,
            "ma20": round(ma20, 2) if ma20 is not None else None,
            "atr14": round(atr14, 2) if atr14 is not None else None,
            "atr14_pct": round(atr14 / close * 100, 2) if atr14 is not None and close > 0 else None,
            "prev_high_20": round(prev_high_20, 2) if prev_high_20 is not None else None,
            "prev_high_distance_pct": prev_high_distance_pct,
            "price_vs_ma5_pct": price_vs_ma5_pct,
            "price_vs_ma20_pct": price_vs_ma20_pct,
            "daily_volume_ratio": round(daily_volume_ratio, 2) if daily_volume_ratio is not None else None,
            "trend_score": trend_score,
            "trend_label": self._trend_label(trend_score),
            "position_score": position_score,
        }

    @staticmethod
    def _row_value(row: Any, key: str) -> Any:
        """Read a value from a pandas row-like object."""
        try:
            return row.get(key)
        except AttributeError:
            return None

    @staticmethod
    def _float_or_none(value: Any) -> Optional[float]:
        """Return a finite float or None."""
        try:
            result = float(value)
        except (TypeError, ValueError):
            return None
        if math.isnan(result):
            return None
        return result

    @classmethod
    def _rolling_previous_high(cls, df: Any, window: int = 20) -> Optional[float]:
        """Return prior rolling high excluding the latest bar."""
        if df is None or len(df) < 2 or "high" not in df.columns:
            return None
        highs = df["high"].iloc[max(0, len(df) - window - 1) : len(df) - 1]
        values = [cls._float_or_none(value) for value in highs]
        values = [value for value in values if value is not None]
        return max(values) if values else None

    @classmethod
    def _calculate_atr(cls, df: Any, *, window: int = 14) -> Optional[float]:
        """Calculate a lightweight ATR from recent daily bars."""
        if df is None or len(df) < 2 or not {"high", "low", "close"}.issubset(df.columns):
            return None
        rows = df.tail(window + 1)
        true_ranges: List[float] = []
        prev_close: Optional[float] = None
        for _, row in rows.iterrows():
            high = cls._float_or_none(row.get("high"))
            low = cls._float_or_none(row.get("low"))
            close = cls._float_or_none(row.get("close"))
            if high is None or low is None:
                prev_close = close
                continue
            candidates = [high - low]
            if prev_close is not None:
                candidates.extend([abs(high - prev_close), abs(low - prev_close)])
            true_ranges.append(max(candidates))
            prev_close = close
        if not true_ranges:
            return None
        return sum(true_ranges[-window:]) / min(len(true_ranges), window)

    @staticmethod
    def _technical_trend_score(
        close: float,
        ma5: Optional[float],
        ma10: Optional[float],
        ma20: Optional[float],
        prev_close: Optional[float],
    ) -> float:
        """Score moving-average trend from 0 to 100."""
        score = 20.0
        if ma5 and close >= ma5:
            score += 20.0
        if ma5 and ma10 and ma5 >= ma10:
            score += 20.0
        if ma10 and ma20 and ma10 >= ma20:
            score += 20.0
        if ma20 and close >= ma20:
            score += 10.0
        if prev_close and close >= prev_close:
            score += 10.0
        return round(max(0.0, min(100.0, score)), 2)

    @classmethod
    def _technical_position_score(
        cls,
        close: float,
        ma5: Optional[float],
        ma20: Optional[float],
        prev_high_20: Optional[float],
    ) -> float:
        """Score whether price is tradable rather than overextended."""
        score = 45.0
        ma5_distance = cls._pct_distance_raw(close, ma5)
        ma20_distance = cls._pct_distance_raw(close, ma20)
        prev_high_distance = cls._pct_distance_raw(close, prev_high_20)

        if ma5_distance is not None:
            if -2.5 <= ma5_distance <= 5.0:
                score += 25.0
            elif ma5_distance <= 8.0:
                score += 10.0
            else:
                score -= 15.0
        if ma20_distance is not None:
            if ma20_distance >= -2.0:
                score += 15.0
            if ma20_distance > 18.0:
                score -= 15.0
        if prev_high_distance is not None:
            if -3.0 <= prev_high_distance <= 2.0:
                score += 15.0
            elif prev_high_distance > 8.0:
                score -= 10.0
        return round(max(0.0, min(100.0, score)), 2)

    @staticmethod
    def _trend_label(score: float) -> str:
        """Return a stable trend label for display and backtests."""
        if score >= 75:
            return "strong_bull"
        if score >= 60:
            return "bull"
        if score >= 45:
            return "neutral"
        return "bear"

    @classmethod
    def _pct_distance(cls, value: Optional[float], anchor: Optional[float]) -> Optional[float]:
        """Return rounded percentage distance from anchor."""
        raw = cls._pct_distance_raw(value, anchor)
        return round(raw, 2) if raw is not None else None

    @staticmethod
    def _pct_distance_raw(value: Optional[float], anchor: Optional[float]) -> Optional[float]:
        """Return raw percentage distance from anchor."""
        if value is None or anchor is None or anchor <= 0:
            return None
        return (value - anchor) / anchor * 100

    def _build_market_filter(
        self,
        *,
        candidate: DiscoveryCandidate,
        market_context: Dict[str, Any],
        top_sectors: Sequence[Dict[str, Any]],
        bottom_sectors: Sequence[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Build combined market, sector, liquidity, and technical filter context."""
        sector_score, sector_reason = self._sector_strength(candidate.sectors, top_sectors, bottom_sectors)
        market_score = self._float_or_none(market_context.get("market_score"))
        if market_score is None:
            market_score = 50.0
        quote_score = self._quote_quality_score(candidate)
        liquidity_score = self._liquidity_score(candidate, candidate.technical_context)
        trend_score = (
            self._float_or_none(candidate.technical_context.get("trend_score"))
            if candidate.technical_context
            else None
        )
        position_score = (
            self._float_or_none(candidate.technical_context.get("position_score"))
            if candidate.technical_context
            else None
        )
        trend_score = 50.0 if trend_score is None else trend_score
        position_score = 50.0 if position_score is None else position_score
        composite = (
            market_score * 0.2
            + sector_score * 0.25
            + liquidity_score * 0.15
            + quote_score * 0.1
            + trend_score * 0.2
            + position_score * 0.1
        )

        return {
            "market_trend": market_context.get("market_trend") or "unknown",
            "market_score": round(market_score, 2),
            "sector_score": round(sector_score, 2),
            "sector_reason": sector_reason,
            "quote_score": round(quote_score, 2),
            "liquidity_score": round(liquidity_score, 2),
            "trend_score": round(trend_score, 2),
            "position_score": round(position_score, 2),
            "composite_score": round(composite, 2),
            "passed": composite >= 60.0,
        }

    def _sector_strength(
        self,
        sectors: Sequence[str],
        top_sectors: Sequence[Dict[str, Any]],
        bottom_sectors: Sequence[Dict[str, Any]],
    ) -> Tuple[float, str]:
        """Score whether candidate industries align with current sector rankings."""
        if not sectors or (not top_sectors and not bottom_sectors):
            return 50.0, "sector ranking unavailable"

        normalized_sectors = [sector.lower() for sector in sectors if sector]
        for item in top_sectors:
            name = str(item.get("name") or "").lower()
            change_pct = self._float_or_none(item.get("change_pct"))
            if any(sector in name or name in sector for sector in normalized_sectors):
                score = 75.0 + min(max(change_pct or 0.0, 0.0), 5.0) * 5.0
                return min(100.0, score), f"matched leading sector {item.get('name')}"

        for item in bottom_sectors:
            name = str(item.get("name") or "").lower()
            change_pct = self._float_or_none(item.get("change_pct"))
            if any(sector in name or name in sector for sector in normalized_sectors):
                score = 35.0 + max(min(change_pct or 0.0, 0.0), -5.0) * 3.0
                return max(0.0, score), f"matched lagging sector {item.get('name')}"

        return 55.0, "sector not in top/bottom rankings"

    @staticmethod
    def _quote_quality_score(candidate: DiscoveryCandidate) -> float:
        """Score quote liquidity and price confirmation."""
        score = 45.0
        change_pct = candidate.change_pct if candidate.change_pct is not None else 0.0
        volume_ratio = candidate.volume_ratio if candidate.volume_ratio is not None else 0.0
        turnover_rate = candidate.turnover_rate if candidate.turnover_rate is not None else 0.0

        if -1.0 <= change_pct <= 6.5:
            score += 20.0
        elif change_pct > 8.0:
            score -= 20.0
        if volume_ratio >= 1.2:
            score += 20.0
        elif volume_ratio >= 0.8:
            score += 8.0
        if turnover_rate >= 1.0:
            score += 15.0
        elif turnover_rate > 0:
            score += 5.0
        return round(max(0.0, min(100.0, score)), 2)

    def _liquidity_score(self, candidate: DiscoveryCandidate, technical: Dict[str, Any]) -> float:
        """Score volume ratio, turnover, and daily transaction amount."""
        score = 30.0
        volume_ratio = candidate.volume_ratio if candidate.volume_ratio is not None else 0.0
        turnover_rate = candidate.turnover_rate if candidate.turnover_rate is not None else 0.0
        amount = self._float_or_none(technical.get("amount")) if technical else None

        if volume_ratio >= 1.5:
            score += 25.0
        elif volume_ratio >= 1.0:
            score += 15.0
        if turnover_rate >= 2.0:
            score += 25.0
        elif turnover_rate >= 0.8:
            score += 15.0
        if amount is not None:
            if amount >= 100_000_000:
                score += 20.0
            elif amount >= 50_000_000:
                score += 10.0
        return round(max(0.0, min(100.0, score)), 2)

    def _fetch_tencent_realtime_quotes(self, codes: Sequence[str]) -> Dict[str, UnifiedRealtimeQuote]:
        """Fetch candidate quotes from Tencent in one lightweight request."""
        unique_codes = [code for code in dict.fromkeys(codes) if code]
        if not unique_codes:
            return {}

        try:
            import requests
            from data_provider.akshare_fetcher import TENCENT_REALTIME_ENDPOINT, USER_AGENTS, _to_sina_tx_symbol
        except Exception as exc:
            logger.debug("Tencent batch quote dependencies unavailable: %s", exc)
            return {}

        symbol_to_code = {}
        symbols = []
        for code in unique_codes:
            try:
                symbol = _to_sina_tx_symbol(code)
            except Exception:
                continue
            symbol_to_code[symbol] = code
            symbols.append(symbol)
        if not symbols:
            return {}

        url = f"http://{TENCENT_REALTIME_ENDPOINT}={','.join(symbols)}"
        headers = {
            "Referer": "http://finance.qq.com",
            "User-Agent": random.choice(USER_AGENTS),
        }

        try:
            response = requests.get(url, headers=headers, timeout=8)
            response.encoding = "gbk"
            response.raise_for_status()
        except Exception as exc:
            logger.warning("Tencent batch realtime quote request failed: %s", exc)
            return {}

        quotes: Dict[str, UnifiedRealtimeQuote] = {}
        for payload in response.text.split(";"):
            quote = self._parse_tencent_quote_payload(payload, symbol_to_code)
            if quote is not None and quote.has_basic_data():
                quotes[quote.code] = quote

        logger.info("Tencent batch realtime quotes loaded %s/%s candidates", len(quotes), len(unique_codes))
        return quotes

    @staticmethod
    def _parse_tencent_quote_payload(
        payload: str,
        symbol_to_code: Dict[str, str],
    ) -> Optional[UnifiedRealtimeQuote]:
        """Parse one Tencent quote payload into the unified realtime quote shape."""
        text = payload.strip()
        if not text or "=" not in text:
            return None

        prefix, raw_value = text.split("=", 1)
        symbol = prefix.rsplit("_", 1)[-1]
        code = symbol_to_code.get(symbol)
        data_start = raw_value.find('"')
        data_end = raw_value.rfind('"')
        if not code or data_start == -1 or data_end == -1:
            return None

        fields = raw_value[data_start + 1 : data_end].split("~")
        if len(fields) < 45:
            return None

        volume_lots = safe_int(fields[6]) if len(fields) > 6 else None
        circ_mv = safe_float(fields[44]) if len(fields) > 44 else None
        total_mv = safe_float(fields[45]) if len(fields) > 45 else None

        return UnifiedRealtimeQuote(
            code=code,
            name=fields[1] if len(fields) > 1 else "",
            source=RealtimeSource.TENCENT,
            price=safe_float(fields[3]),
            change_pct=safe_float(fields[32]) if len(fields) > 32 else None,
            change_amount=safe_float(fields[31]) if len(fields) > 31 else None,
            volume=volume_lots * 100 if volume_lots is not None else None,
            open_price=safe_float(fields[5]) if len(fields) > 5 else None,
            high=safe_float(fields[33]) if len(fields) > 33 else None,
            low=safe_float(fields[34]) if len(fields) > 34 else None,
            pre_close=safe_float(fields[4]) if len(fields) > 4 else None,
            turnover_rate=safe_float(fields[38]) if len(fields) > 38 else None,
            amplitude=safe_float(fields[43]) if len(fields) > 43 else None,
            volume_ratio=safe_float(fields[49]) if len(fields) > 49 else None,
            pe_ratio=safe_float(fields[39]) if len(fields) > 39 else None,
            pb_ratio=safe_float(fields[46]) if len(fields) > 46 else None,
            circ_mv=circ_mv * 100000000 if circ_mv is not None else None,
            total_mv=total_mv * 100000000 if total_mv is not None else None,
        )

    def _apply_quote_confirmation(
        self,
        candidate: DiscoveryCandidate,
        quote: UnifiedRealtimeQuote,
    ) -> None:
        """Apply quote fields and quote-driven score adjustments to one candidate."""
        candidate.price = quote.price
        candidate.change_pct = quote.change_pct
        candidate.volume_ratio = quote.volume_ratio
        candidate.turnover_rate = quote.turnover_rate
        candidate.open_price = quote.open_price
        candidate.high = quote.high
        candidate.low = quote.low
        candidate.pre_close = quote.pre_close
        if quote.name:
            candidate.name = quote.name

        score_delta = 0.0
        for trigger in candidate.triggers:
            trigger_delta = self._quote_confirmation_adjustment(trigger.sentiment, quote)
            if trigger_delta == 0:
                continue
            trigger.weight = round(trigger.weight + trigger_delta, 2)
            score_delta += trigger_delta
        candidate.score += score_delta

    def _fallback_stock_refs(self) -> List[StockRef]:
        """Build stock references from static concept maps."""
        refs: Dict[str, StockRef] = {}
        for industry in self.knowledge_base.get_all_industries():
            for stock in self.knowledge_base.get_related_stocks([industry]):
                refs.setdefault(
                    stock["code"],
                    StockRef(
                        code=stock["code"],
                        name=stock["name"],
                        source="knowledge_base",
                        weight=float(stock.get("weight", 0.7)),
                    ),
                )
        for concept in self.CONCEPT_MAPPING.values():
            for stock in concept["stocks"]:
                refs.setdefault(
                    stock["code"],
                    StockRef(
                        code=stock["code"],
                        name=stock["name"],
                        source="concept_map",
                        weight=float(stock.get("weight", 0.7)),
                    ),
                )
        return list(refs.values())

    def _classify_event(self, text: str) -> EventProfile:
        """Classify one news title with deterministic rules."""
        for event_type, pattern, score in self.NEGATIVE_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                return EventProfile(event_type=event_type, sentiment="bearish", base_score=score, risk=True)
        for event_type, pattern, score in self.POSITIVE_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                return EventProfile(event_type=event_type, sentiment="bullish", base_score=score)
        for event_type, pattern, score in self.NEUTRAL_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                return EventProfile(event_type=event_type, sentiment="neutral", base_score=score)
        kb_sentiment = self.knowledge_base.detect_sentiment(text)
        if kb_sentiment == "bullish":
            return EventProfile(event_type="industry", sentiment="bullish", base_score=5.0)
        if kb_sentiment == "bearish":
            return EventProfile(event_type="risk", sentiment="bearish", base_score=-6.0, risk=True)
        return EventProfile(event_type="other", sentiment="neutral", base_score=1.0)

    def _match_industries(self, text: str) -> List[str]:
        """Match static industries and concepts."""
        industries: List[str] = []
        for industry, info in self.knowledge_base.INDUSTRY_STOCK_MAPPING.items():
            if any(self._keyword_matches(keyword, text) for keyword in info["keywords"]):
                industries.append(industry)
        for concept, info in self.CONCEPT_MAPPING.items():
            if any(self._keyword_matches(keyword, text) for keyword in info["keywords"]):
                industries.append(concept)
        return list(dict.fromkeys(industries))

    @staticmethod
    def _keyword_matches(keyword: str, text: str) -> bool:
        """Match Chinese keywords by containment and short Latin keywords by token boundary."""
        if not keyword:
            return False
        if re.fullmatch(r"[A-Za-z0-9+#.-]+", keyword):
            return re.search(rf"(?<![A-Za-z0-9]){re.escape(keyword)}(?![A-Za-z0-9])", text, re.IGNORECASE) is not None
        return keyword.lower() in text.lower()

    def _map_news_to_stocks(
        self,
        item: FastBullNewsItem,
        industries: Sequence[str],
        stock_refs: Sequence[StockRef],
        *,
        allow_prefix_resolver: bool = False,
    ) -> List[StockMapping]:
        """Map one news item to stock references."""
        text = item.title
        mapped: Dict[str, StockMapping] = {}

        for ref in stock_refs:
            if self._name_mentioned(ref.name, text):
                mapped[ref.code] = StockMapping(
                    ref=ref,
                    reason="direct stock mention",
                    weight=1.0,
                    source="direct_stock",
                    confidence=self.MAPPING_CONFIDENCE["direct_stock"],
                )

        prefix_name = self._extract_prefix_name(text)
        if (
            allow_prefix_resolver
            and prefix_name
            and not any(mapping.ref.name == prefix_name for mapping in mapped.values())
        ):
            prefix_ref = self._resolve_prefix_stock_ref(prefix_name)
            if prefix_ref is not None and prefix_ref.code not in mapped:
                mapped[prefix_ref.code] = StockMapping(
                    ref=prefix_ref,
                    reason="direct company prefix",
                    weight=0.95,
                    source="direct_prefix",
                    confidence=self.MAPPING_CONFIDENCE["direct_prefix"],
                )

        kb_stocks = self.knowledge_base.get_related_stocks(list(industries))
        for stock in kb_stocks:
            code = stock["code"]
            if code not in mapped:
                mapped[code] = StockMapping(
                    ref=StockRef(
                        code=code,
                        name=stock["name"],
                        source="knowledge_base",
                        weight=float(stock.get("weight", 0.7)),
                    ),
                    reason="industry knowledge-base match",
                    weight=float(stock.get("weight", 0.7)) * 0.9,
                    source="industry",
                    confidence=self.MAPPING_CONFIDENCE["industry"],
                )

        for industry in industries:
            concept = self.CONCEPT_MAPPING.get(industry)
            if not concept:
                continue
            for stock in concept["stocks"]:
                code = stock["code"]
                if code not in mapped:
                    mapped[code] = StockMapping(
                        ref=StockRef(
                            code=code,
                            name=stock["name"],
                            source="concept_map",
                            weight=float(stock.get("weight", 0.7)),
                        ),
                        reason="concept-chain match",
                        weight=float(stock.get("weight", 0.7)) * 0.75,
                        source="concept",
                        confidence=self.MAPPING_CONFIDENCE["concept"],
                    )

        return list(mapped.values())

    @staticmethod
    def _extract_prefix_name(text: str) -> Optional[str]:
        """Extract a company-like prefix such as '科威尔：...'."""
        match = re.match(r"^([\u4e00-\u9fa5A-Za-z0-9＊*]{2,8})[:：]", text.strip())
        if not match:
            return None

        name = match.group(1).strip()
        non_company_words = (
            "政府",
            "官员",
            "总统",
            "央行",
            "部长",
            "美联储",
            "欧盟",
            "北约",
            "高盛",
            "摩根",
            "花旗",
            "瑞银",
            "美银",
            "汇丰",
            "野村",
            "三井住友",
            "SK海力士",
            "英伟达",
            "苹果",
            "特斯拉",
            "微软",
            "谷歌",
            "亚马逊",
            "Meta",
            "OpenAI",
            "Binance",
            "CZ",
        )
        if any(word in name for word in non_company_words):
            return None
        return name

    def _resolve_prefix_stock_ref(self, name: str) -> Optional[StockRef]:
        """Resolve a company prefix to a stock reference."""
        if name in self._prefix_ref_cache:
            return self._prefix_ref_cache[name]

        try:
            from src.services.name_to_code_resolver import resolve_name_to_code_exact

            code = resolve_name_to_code_exact(name)
        except Exception as exc:
            logger.debug("Prefix stock resolution failed for %s: %s", name, exc)
            code = None

        if not code:
            self._prefix_ref_cache[name] = None
            return None

        ref = StockRef(code=code, name=name, source="name_resolver", weight=1.0)
        self._prefix_ref_cache[name] = ref
        return ref

    @staticmethod
    def _name_mentioned(name: str, text: str) -> bool:
        """Return whether a stock name is explicitly mentioned."""
        if not name or len(name) < 2:
            return False
        normalized_name = name.replace(" ", "")
        normalized_text = text.replace(" ", "")
        if normalized_name in normalized_text:
            return True
        if normalized_name.endswith("A") and normalized_name[:-1] in normalized_text:
            return len(normalized_name[:-1]) >= 3
        return False

    def _upsert_candidate(
        self,
        *,
        candidate_map: Dict[str, DiscoveryCandidate],
        ref: StockRef,
        item: FastBullNewsItem,
        event: EventProfile,
        reason: str,
        mapping_weight: float,
        mapping_source: str,
        mapping_confidence: float,
        quote: Optional[UnifiedRealtimeQuote],
        sectors: Sequence[str],
    ) -> None:
        """Add one trigger contribution to a candidate."""
        candidate = candidate_map.get(ref.code)
        if candidate is None:
            candidate = DiscoveryCandidate(
                code=ref.code,
                name=ref.name,
                score=0.0,
                raw_score=0.0,
                sentiment="neutral",
                action="observe",
                confidence=0.0,
                reason="",
            )
            candidate_map[ref.code] = candidate

        trigger_weight = self._score_trigger(event, item, mapping_weight, quote)
        trigger_weight *= self._mapping_repetition_multiplier(candidate, mapping_source)
        candidate.score += trigger_weight
        candidate.mapping_counts[mapping_source] = candidate.mapping_counts.get(mapping_source, 0) + 1
        if mapping_confidence > candidate.mapping_confidence:
            candidate.mapping_confidence = mapping_confidence
        if self.MAPPING_PRIORITY.get(mapping_source, 0) > self.MAPPING_PRIORITY.get(candidate.mapping_source, 0):
            candidate.mapping_source = mapping_source
        candidate.triggers.append(
            CandidateTrigger(
                news_id=item.news_id,
                title=item.title,
                released_at=item.released_at,
                event_type=event.event_type,
                sentiment=event.sentiment,
                reason=reason,
                weight=round(trigger_weight, 2),
                url=item.url,
                mapping_source=mapping_source,
                mapping_confidence=mapping_confidence,
            )
        )
        candidate.sectors = list(dict.fromkeys([*candidate.sectors, *sectors]))
        candidate.event_types = list(dict.fromkeys([*candidate.event_types, event.event_type]))

        if quote is not None:
            candidate.price = quote.price
            candidate.change_pct = quote.change_pct
            candidate.volume_ratio = quote.volume_ratio
            candidate.turnover_rate = quote.turnover_rate
            candidate.open_price = quote.open_price
            candidate.high = quote.high
            candidate.low = quote.low
            candidate.pre_close = quote.pre_close

    @staticmethod
    def _mapping_repetition_multiplier(candidate: DiscoveryCandidate, mapping_source: str) -> float:
        """Reduce marginal score from broad repeated mapping sources."""
        existing = candidate.mapping_counts.get(mapping_source, 0)
        if mapping_source == "concept":
            if existing >= 8:
                return 0.35
            if existing >= 5:
                return 0.5
            if existing >= 3:
                return 0.7
        if mapping_source == "industry":
            if existing >= 8:
                return 0.55
            if existing >= 5:
                return 0.75
        return 1.0

    def _score_trigger(
        self,
        event: EventProfile,
        item: FastBullNewsItem,
        mapping_weight: float,
        quote: Optional[UnifiedRealtimeQuote],
    ) -> float:
        """Score one candidate trigger."""
        score = event.base_score * max(0.4, mapping_weight)
        if item.important:
            score += 3.0 if event.sentiment != "bearish" else -3.0
        age_minutes = max(0.0, (datetime.now() - item.released_at).total_seconds() / 60)
        recency = max(0.0, 6.0 - math.log1p(age_minutes))
        score += recency if event.sentiment != "bearish" else -recency * 0.5

        if quote is not None:
            score += self._quote_confirmation_adjustment(event.sentiment, quote)

        return score

    @staticmethod
    def _quote_confirmation_adjustment(sentiment: str, quote: UnifiedRealtimeQuote) -> float:
        """Score adjustment from realtime market confirmation."""
        change_pct = quote.change_pct if quote.change_pct is not None else 0.0
        volume_ratio = quote.volume_ratio if quote.volume_ratio is not None else 0.0
        turnover_rate = quote.turnover_rate if quote.turnover_rate is not None else 0.0

        if sentiment == "bullish":
            return (
                min(max(change_pct, -2.0), 6.0) * 0.8
                + min(max(volume_ratio - 1.0, 0.0), 3.0) * 2.0
                + min(max(turnover_rate - 2.0, 0.0), 8.0) * 0.4
            )
        if sentiment == "bearish":
            return -min(max(abs(min(change_pct, 0.0)), 0.0), 6.0)
        return 0.0

    def _finalize_candidate(self, candidate: DiscoveryCandidate) -> None:
        """Finalize score, risk flags, action, and confidence."""
        candidate.triggers.sort(key=lambda t: (t.weight, t.released_at), reverse=True)
        candidate.triggers = candidate.triggers[:5]

        bullish = sum(1 for t in candidate.triggers if t.sentiment == "bullish")
        bearish = sum(1 for t in candidate.triggers if t.sentiment == "bearish")
        if bearish > bullish:
            candidate.sentiment = "bearish"
        elif bullish > bearish:
            candidate.sentiment = "bullish"
        else:
            candidate.sentiment = "neutral"

        self._apply_risk_flags(candidate)
        risk_penalty = len(candidate.risk_flags) * 4.0
        if candidate.sentiment == "bearish":
            risk_penalty += 8.0
        candidate.raw_score = round(max(0.0, candidate.score - risk_penalty), 2)
        candidate.score = self._normalize_candidate_score(candidate.raw_score)
        candidate.confidence = round(min(0.98, max(0.05, candidate.score / 100)), 2)

        if candidate.sentiment == "bearish":
            candidate.action = "risk_watch"
        elif candidate.score >= self.FOCUS_SCORE_THRESHOLD and not candidate.risk_flags:
            candidate.action = "focus"
        elif candidate.score >= self.OBSERVE_SCORE_THRESHOLD:
            candidate.action = "observe"
        else:
            candidate.action = "low_priority"

        candidate.trade_plan = self._build_trade_plan(candidate)
        candidate.signal_version = self.SIGNAL_VERSION

        top_trigger = candidate.triggers[0] if candidate.triggers else None
        if top_trigger:
            candidate.reason = f"{top_trigger.title} ({top_trigger.reason})"
        else:
            candidate.reason = "Matched from news flow"
        candidate.features = self._build_signal_features(candidate)

    def _build_signal_features(self, candidate: DiscoveryCandidate) -> Dict[str, Any]:
        """Build a stable feature snapshot for storage and later audits."""
        trade_plan = candidate.trade_plan
        return {
            "score": candidate.score,
            "raw_score": candidate.raw_score,
            "confidence": candidate.confidence,
            "sentiment": candidate.sentiment,
            "action": candidate.action,
            "mapping_source": candidate.mapping_source,
            "mapping_confidence": candidate.mapping_confidence,
            "mapping_counts": dict(candidate.mapping_counts),
            "event_types": list(candidate.event_types),
            "risk_flags": list(candidate.risk_flags),
            "news_ids": [trigger.news_id for trigger in candidate.triggers if trigger.news_id],
            "technical_context": dict(candidate.technical_context),
            "market_filter": dict(candidate.market_filter),
            "trade_plan": {
                "rule_id": getattr(trade_plan, "rule_id", None),
                "entry_signal": getattr(trade_plan, "entry_signal", None),
                "decision_signal": getattr(trade_plan, "decision_signal", None),
                "backtest_signal": getattr(trade_plan, "backtest_signal", None),
                "risk_reward": getattr(trade_plan, "risk_reward", None),
                "valid_for_days": getattr(trade_plan, "valid_for_days", None),
                "time_stop_days": getattr(trade_plan, "time_stop_days", None),
                "exit_rule_id": getattr(trade_plan, "exit_rule_id", None),
                "signal_invalidation_rule": getattr(trade_plan, "signal_invalidation_rule", None),
                "signal_invalidation_price": getattr(trade_plan, "signal_invalidation_price", None),
                "weak_market_action": getattr(trade_plan, "weak_market_action", None),
                "weak_market_position_pct": getattr(trade_plan, "weak_market_position_pct", None),
                "add_on_rule": getattr(trade_plan, "add_on_rule", None),
                "add_on_trigger_price": getattr(trade_plan, "add_on_trigger_price", None),
                "add_on_position_pct": getattr(trade_plan, "add_on_position_pct", None),
            },
        }

    @classmethod
    def _normalize_candidate_score(cls, raw_score: float) -> float:
        """Convert cumulative raw heat into a stable 0-100 display score."""
        raw = max(0.0, float(raw_score or 0.0))
        if raw <= 0:
            return 0.0
        half_life = max(1.0, cls.SCORE_NORMALIZATION_HALF_LIFE)
        return round(min(100.0, raw / (raw + half_life) * 100), 2)

    def _build_trade_plan(self, candidate: DiscoveryCandidate) -> TradePlan:
        """Build a deterministic long-only trade plan from news and quote state."""
        price = self._positive_price(candidate.price)
        if price is None:
            return TradePlan(
                entry_signal="wait_market_data",
                entry_label="等待行情",
                rule_id="news_wait_quote_v1",
                backtest_signal="cash",
                decision_signal="wait",
                decision_label="等",
                decision_reason="等待实时行情",
                invalid_reason="missing realtime quote",
                notes=["Realtime quote is required before creating a price-based entry."],
            )

        if candidate.sentiment == "bearish" or candidate.risk_flags:
            return TradePlan(
                entry_signal="avoid",
                entry_label="不买",
                rule_id="news_avoid_risk_v1",
                backtest_signal="cash",
                decision_signal="avoid",
                decision_label="不买",
                decision_reason="利空或风险标记，不进入买入池",
                planned_entry_price=None,
                current_price=price,
                position_pct=0,
                invalid_reason="bearish sentiment or risk flags",
                notes=["Risk signal exists; keep it out of the long-only candidate pool."],
            )

        change_pct = candidate.change_pct if candidate.change_pct is not None else 0.0
        volume_ratio = candidate.volume_ratio if candidate.volume_ratio is not None else 0.0
        high = self._positive_price(candidate.high) or price
        low = self._positive_price(candidate.low) or price
        pre_close = self._positive_price(candidate.pre_close) or self._infer_pre_close(price, change_pct) or price

        if candidate.score < self.OBSERVE_SCORE_THRESHOLD:
            return TradePlan(
                entry_signal="avoid",
                entry_label="不买",
                rule_id="news_avoid_low_score_v1",
                backtest_signal="cash",
                decision_signal="avoid",
                decision_label="不买",
                decision_reason="新闻热度未达到可交易阈值",
                current_price=price,
                invalid_reason="score below tradable threshold",
                notes=["News heat is not strong enough for a backtestable long entry."],
            )

        if change_pct >= 7.0:
            entry_high = self._round_price(price * 0.985)
            entry_low = self._round_price(price * 0.955)
            planned_entry = self._round_price((entry_low + entry_high) / 2)
            stop_loss = self._round_price(min(entry_low * 0.965, pre_close * 0.985))
            take_profit = self._round_price(planned_entry * 1.08)
            return self._complete_trade_plan(
                candidate=candidate,
                entry_signal="buy_pullback",
                entry_label="等回踩",
                rule_id="news_pullback_after_spike_v1",
                backtest_signal="long",
                planned_entry_price=planned_entry,
                entry_low=entry_low,
                entry_high=entry_high,
                trigger_price=entry_high,
                stop_loss=stop_loss,
                take_profit=take_profit,
                position_pct=self._position_pct(candidate, aggressive=False),
                valid_for_days=self.PULLBACK_SIGNAL_VALID_DAYS,
                time_stop_days=self.PULLBACK_TIME_STOP_DAYS,
                current_price=price,
                notes=[
                    "Do not chase after a large intraday spike.",
                    "Backtest fill rule: low <= entry_high after signal day.",
                ],
            )

        near_day_high = high > 0 and price >= high * 0.985
        strong_quote = change_pct >= 2.0 or volume_ratio >= 1.5 or near_day_high
        if strong_quote:
            trigger_price = self._round_price(max(high, price))
            entry_low = trigger_price
            entry_high = self._round_price(trigger_price * 1.006)
            planned_entry = self._round_price((entry_low + entry_high) / 2)
            stop_anchor = min(pre_close * 0.985, low * 0.995, planned_entry * 0.965)
            stop_loss = self._round_price(stop_anchor)
            take_profit = self._round_price(planned_entry * 1.08)
            return self._complete_trade_plan(
                candidate=candidate,
                entry_signal="buy_breakout",
                entry_label="突破买",
                rule_id="news_breakout_confirmed_v1",
                backtest_signal="long",
                planned_entry_price=planned_entry,
                entry_low=entry_low,
                entry_high=entry_high,
                trigger_price=trigger_price,
                stop_loss=stop_loss,
                take_profit=take_profit,
                position_pct=self._position_pct(candidate, aggressive=True),
                valid_for_days=self.BREAKOUT_SIGNAL_VALID_DAYS,
                time_stop_days=self.BREAKOUT_TIME_STOP_DAYS,
                current_price=price,
                notes=[
                    "Buy only when the current quote is inside the entry zone and not above the upper bound.",
                    "Backtest fill rule: high >= trigger_price after signal day.",
                ],
            )

        entry_high = self._round_price(min(price * 1.002, max(price * 0.995, pre_close * 1.015)))
        entry_low = self._round_price(entry_high * 0.985)
        planned_entry = self._round_price((entry_low + entry_high) / 2)
        support_stop = min(low * 0.995, planned_entry * 0.965, pre_close * 0.98)
        stop_loss = self._round_price(support_stop)
        take_profit = self._round_price(planned_entry * 1.075)
        return self._complete_trade_plan(
            candidate=candidate,
            entry_signal="buy_zone",
            entry_label="区间买",
            rule_id="news_pullback_zone_v1",
            backtest_signal="long",
            planned_entry_price=planned_entry,
            entry_low=entry_low,
            entry_high=entry_high,
            trigger_price=entry_high,
            stop_loss=stop_loss,
            take_profit=take_profit,
            position_pct=self._position_pct(candidate, aggressive=False),
            valid_for_days=self.ZONE_SIGNAL_VALID_DAYS,
            time_stop_days=self.ZONE_TIME_STOP_DAYS,
            current_price=price,
            notes=[
                "Buy only inside the entry zone; do not chase above the upper bound.",
                "Backtest fill rule: low <= entry_high after signal day.",
            ],
        )

    def _complete_trade_plan(
        self,
        *,
        candidate: DiscoveryCandidate,
        entry_signal: str,
        entry_label: str,
        rule_id: str,
        backtest_signal: str,
        planned_entry_price: float,
        entry_low: float,
        entry_high: float,
        trigger_price: float,
        stop_loss: float,
        take_profit: float,
        position_pct: int,
        valid_for_days: int,
        time_stop_days: int,
        current_price: float,
        notes: List[str],
    ) -> TradePlan:
        """Create a trade plan with computed risk/reward."""
        risk_reward = self._risk_reward(planned_entry_price, stop_loss, take_profit)
        decision_signal, decision_label, decision_reason, is_actionable = self._trade_decision(
            candidate=candidate,
            entry_signal=entry_signal,
            current_price=current_price,
            entry_low=entry_low,
            entry_high=entry_high,
            trigger_price=trigger_price,
            risk_reward=risk_reward,
        )
        return TradePlan(
            entry_signal=entry_signal,
            entry_label=entry_label,
            rule_id=rule_id,
            backtest_signal=backtest_signal,
            decision_signal=decision_signal,
            decision_label=decision_label,
            decision_reason=decision_reason,
            is_actionable=is_actionable,
            planned_entry_price=planned_entry_price,
            current_price=current_price,
            entry_low=entry_low,
            entry_high=entry_high,
            trigger_price=trigger_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            risk_reward=risk_reward,
            position_pct=position_pct,
            valid_for_days=max(1, int(valid_for_days or 1)),
            time_stop_days=max(1, int(time_stop_days or 1)),
            **self._trade_plan_exit_profile(
                candidate=candidate,
                entry_signal=entry_signal,
                entry_low=entry_low,
                entry_high=entry_high,
                trigger_price=trigger_price,
                position_pct=position_pct,
            ),
            notes=notes,
        )

    def _trade_plan_exit_profile(
        self,
        *,
        candidate: DiscoveryCandidate,
        entry_signal: str,
        entry_low: float,
        entry_high: float,
        trigger_price: float,
        position_pct: int,
    ) -> Dict[str, Any]:
        """Build deterministic add-on and exit rules for one trade plan."""
        market_filter = candidate.market_filter or {}
        market_score = self._float_or_none(market_filter.get("market_score")) or 50.0
        market_trend = str(market_filter.get("market_trend") or "unknown")
        weak_market = market_score < 45.0 or "bear" in market_trend.lower()

        if entry_signal == "buy_breakout":
            invalidation_rule = "close_below_trigger"
            invalidation_price = trigger_price
            add_on_rule = "close_above_breakout_extension"
            add_on_trigger_price = self._round_price(trigger_price * 1.01)
            exit_rule_id = "breakout_exit_v2"
        elif entry_signal == "buy_pullback":
            invalidation_rule = "close_below_pullback_floor"
            invalidation_price = entry_low
            add_on_rule = "reclaim_signal_high"
            add_on_trigger_price = entry_high
            exit_rule_id = "pullback_exit_v2"
        else:
            invalidation_rule = "close_below_entry_low"
            invalidation_price = entry_low
            add_on_rule = "close_above_zone_ceiling"
            add_on_trigger_price = entry_high
            exit_rule_id = "zone_exit_v2"

        add_on_position_pct = min(10, max(0, int(round(position_pct * 0.5))))
        weak_market_position_pct = (
            min(position_pct, max(5, int(round(position_pct * 0.5))))
            if weak_market
            else position_pct
        )
        weak_market_action = "avoid_new_buy_reduce_existing" if weak_market else "normal"
        return {
            "exit_rule_id": exit_rule_id,
            "signal_invalidation_rule": invalidation_rule,
            "signal_invalidation_price": self._round_price(invalidation_price),
            "weak_market_action": weak_market_action,
            "weak_market_position_pct": weak_market_position_pct,
            "add_on_rule": add_on_rule,
            "add_on_trigger_price": self._round_price(add_on_trigger_price),
            "add_on_position_pct": add_on_position_pct,
        }

    def _trade_decision(
        self,
        *,
        candidate: DiscoveryCandidate,
        entry_signal: str,
        current_price: float,
        entry_low: float,
        entry_high: float,
        trigger_price: float,
        risk_reward: Optional[float],
    ) -> Tuple[str, str, str, bool]:
        """Return the immediate buy/wait/avoid decision for the current quote."""
        if entry_low <= current_price <= entry_high:
            if entry_signal == "buy_breakout" and current_price < trigger_price:
                return "wait_breakout", "等", f"等待突破 {trigger_price:.2f}", False
            blockers = self._buy_gate_blockers(candidate, entry_signal=entry_signal, risk_reward=risk_reward)
            if blockers:
                return "wait_filter", "等", "买入门槛未满足：" + "；".join(blockers[:4]), False
            return "buy", "买", "当前价已在买入区间", True

        if current_price < entry_low:
            if entry_signal == "buy_breakout":
                return "wait_breakout", "等", f"等待突破 {trigger_price:.2f}", False
            return "wait_zone", "等", "等待进入买入区间", False

        return "wait_pullback", "等", "当前价高于买入上限，不追高", False

    def _buy_gate_blockers(
        self,
        candidate: DiscoveryCandidate,
        *,
        entry_signal: str,
        risk_reward: Optional[float],
    ) -> List[str]:
        """Return quality blockers that prevent an immediate buy label."""
        blockers: List[str] = []
        mapping_source = candidate.mapping_source or "unknown"
        market_filter = candidate.market_filter or {}
        technical = candidate.technical_context or {}
        risk_reward = risk_reward or 0.0
        change_pct = candidate.change_pct if candidate.change_pct is not None else 0.0
        volume_ratio = candidate.volume_ratio if candidate.volume_ratio is not None else 0.0
        turnover_rate = candidate.turnover_rate if candidate.turnover_rate is not None else 0.0

        if candidate.score < self.BUY_SCORE_THRESHOLD:
            blockers.append(f"评分低于{self.BUY_SCORE_THRESHOLD:.0f}")
        if risk_reward < self.MIN_BUY_RISK_REWARD:
            blockers.append(f"盈亏比低于{self.MIN_BUY_RISK_REWARD:.1f}")
        if change_pct >= 7.0:
            blockers.append("涨幅过高，避免追近涨停")
        if volume_ratio < 0.8 and turnover_rate < 0.8:
            blockers.append("量能/换手不足")

        if mapping_source == "concept":
            if candidate.score < self.CONCEPT_BUY_SCORE_THRESHOLD:
                blockers.append(f"概念链评分低于{self.CONCEPT_BUY_SCORE_THRESHOLD:.0f}")
            if volume_ratio < 1.2 and turnover_rate < 1.2:
                blockers.append("概念链需要放量确认")
            if risk_reward < self.CONCEPT_MIN_BUY_RISK_REWARD:
                blockers.append(f"概念链盈亏比低于{self.CONCEPT_MIN_BUY_RISK_REWARD:.1f}")
            if not market_filter:
                blockers.append("缺少市场/板块过滤数据")
        elif mapping_source == "industry" and candidate.score < self.INDUSTRY_BUY_SCORE_THRESHOLD:
            blockers.append(f"行业扩散评分低于{self.INDUSTRY_BUY_SCORE_THRESHOLD:.0f}")

        market_score = self._float_or_none(market_filter.get("market_score"))
        sector_score = self._float_or_none(market_filter.get("sector_score"))
        filter_score = self._float_or_none(market_filter.get("composite_score"))
        liquidity_score = self._float_or_none(market_filter.get("liquidity_score"))
        trend_score = self._float_or_none(technical.get("trend_score"))
        position_score = self._float_or_none(technical.get("position_score"))
        price_vs_ma5_pct = self._float_or_none(technical.get("price_vs_ma5_pct"))

        if market_filter:
            if filter_score is not None and filter_score < 58.0:
                blockers.append("市场过滤综合分不足")
            if mapping_source in {"concept", "industry"} and sector_score is not None and sector_score < 58.0:
                blockers.append("板块强度不足")
            if mapping_source in {"concept", "industry"} and liquidity_score is not None and liquidity_score < 55.0:
                blockers.append("成交额/换手过滤不足")
            if market_score is not None and market_score < 45.0 and mapping_source != "direct_stock":
                blockers.append("大盘趋势偏弱")
        elif mapping_source in {"concept", "industry"}:
            blockers.append("行业/概念信号缺少市场确认")

        if technical:
            if mapping_source in {"concept", "industry"} and trend_score is not None and trend_score < 58.0:
                blockers.append("趋势位置不足")
            if mapping_source == "concept" and position_score is not None and position_score < 55.0:
                blockers.append("价格位置不适合概念链追买")
            if price_vs_ma5_pct is not None and price_vs_ma5_pct > 8.0:
                blockers.append("偏离MA5过高")
        elif mapping_source in {"concept", "industry"}:
            blockers.append("缺少均线/前高技术过滤")

        if entry_signal == "buy_breakout" and mapping_source == "concept" and volume_ratio < 1.5:
            blockers.append("概念突破需要更强量比")

        return list(dict.fromkeys(blockers))

    @staticmethod
    def _positive_price(value: Optional[float]) -> Optional[float]:
        """Return a valid positive price or None."""
        if value is None:
            return None
        try:
            price = float(value)
        except (TypeError, ValueError):
            return None
        if price <= 0 or math.isnan(price):
            return None
        return price

    @staticmethod
    def _infer_pre_close(price: float, change_pct: float) -> Optional[float]:
        """Infer previous close from latest price and percentage change."""
        denominator = 1 + change_pct / 100
        if denominator <= 0:
            return None
        return price / denominator

    @staticmethod
    def _round_price(value: float) -> float:
        """Round to the common A-share tick size."""
        return round(max(0.01, value), 2)

    @staticmethod
    def _risk_reward(entry: float, stop_loss: float, take_profit: float) -> Optional[float]:
        """Return reward-to-risk ratio."""
        risk = entry - stop_loss
        reward = take_profit - entry
        if risk <= 0 or reward <= 0:
            return None
        return round(reward / risk, 2)

    @staticmethod
    def _position_pct(candidate: DiscoveryCandidate, *, aggressive: bool) -> int:
        """Return a conservative position percentage for one signal."""
        if candidate.score >= 85:
            base = 30
        elif candidate.score >= 75:
            base = 25
        elif candidate.score >= 65:
            base = 20
        else:
            base = 10

        if not aggressive:
            base = min(base, 20)
        if candidate.volume_ratio is not None and candidate.volume_ratio >= 4:
            base = min(base, 15)
        return max(0, min(base, 30))

    def _apply_risk_flags(self, candidate: DiscoveryCandidate) -> None:
        """Add deterministic risk flags."""
        flags: List[str] = []
        name_upper = candidate.name.upper()
        if "ST" in name_upper or "*" in candidate.name:
            flags.append("ST or risk-warning stock")
        if candidate.change_pct is not None:
            if candidate.change_pct >= 9.5:
                flags.append("near daily limit-up")
            elif candidate.change_pct <= -7:
                flags.append("sharp intraday sell-off")
        if candidate.volume_ratio is not None and candidate.volume_ratio >= 8:
            flags.append("extreme volume spike")
        if any(t.event_type in {"risk", "earnings_down", "selloff", "accident"} for t in candidate.triggers):
            flags.append("negative corporate event")
        candidate.risk_flags = list(dict.fromkeys(flags))


def discovery_result_to_dict(result: DiscoveryResult) -> Dict[str, Any]:
    """Convert discovery result dataclasses to serializable dicts."""

    def trigger_to_dict(trigger: CandidateTrigger) -> Dict[str, Any]:
        return {
            "news_id": trigger.news_id,
            "title": trigger.title,
            "released_at": trigger.released_at.isoformat(),
            "event_type": trigger.event_type,
            "sentiment": trigger.sentiment,
            "reason": trigger.reason,
            "weight": trigger.weight,
            "url": trigger.url,
            "mapping_source": trigger.mapping_source,
            "mapping_confidence": trigger.mapping_confidence,
        }

    def trade_plan_to_dict(plan: Optional[TradePlan]) -> Optional[Dict[str, Any]]:
        if plan is None:
            return None
        return {
            "entry_signal": plan.entry_signal,
            "entry_label": plan.entry_label,
            "rule_id": plan.rule_id,
            "backtest_signal": plan.backtest_signal,
            "decision_signal": plan.decision_signal,
            "decision_label": plan.decision_label,
            "decision_reason": plan.decision_reason,
            "is_actionable": plan.is_actionable,
            "planned_entry_price": plan.planned_entry_price,
            "current_price": plan.current_price,
            "entry_low": plan.entry_low,
            "entry_high": plan.entry_high,
            "trigger_price": plan.trigger_price,
            "stop_loss": plan.stop_loss,
            "take_profit": plan.take_profit,
            "risk_reward": plan.risk_reward,
            "position_pct": plan.position_pct,
            "valid_for_days": plan.valid_for_days,
            "time_stop_days": plan.time_stop_days,
            "exit_rule_id": plan.exit_rule_id,
            "signal_invalidation_rule": plan.signal_invalidation_rule,
            "signal_invalidation_price": plan.signal_invalidation_price,
            "weak_market_action": plan.weak_market_action,
            "weak_market_position_pct": plan.weak_market_position_pct,
            "add_on_rule": plan.add_on_rule,
            "add_on_trigger_price": plan.add_on_trigger_price,
            "add_on_position_pct": plan.add_on_position_pct,
            "invalid_reason": plan.invalid_reason,
            "notes": plan.notes,
        }

    def candidate_to_dict(candidate: DiscoveryCandidate) -> Dict[str, Any]:
        return {
            "code": candidate.code,
            "name": candidate.name,
            "score": candidate.score,
            "raw_score": candidate.raw_score,
            "sentiment": candidate.sentiment,
            "action": candidate.action,
            "confidence": candidate.confidence,
            "reason": candidate.reason,
            "sectors": candidate.sectors,
            "event_types": candidate.event_types,
            "triggers": [trigger_to_dict(t) for t in candidate.triggers],
            "price": candidate.price,
            "change_pct": candidate.change_pct,
            "volume_ratio": candidate.volume_ratio,
            "turnover_rate": candidate.turnover_rate,
            "open_price": candidate.open_price,
            "high": candidate.high,
            "low": candidate.low,
            "pre_close": candidate.pre_close,
            "risk_flags": candidate.risk_flags,
            "mapping_source": candidate.mapping_source,
            "mapping_confidence": candidate.mapping_confidence,
            "mapping_counts": candidate.mapping_counts,
            "technical_context": candidate.technical_context,
            "market_filter": candidate.market_filter,
            "signal_version": candidate.signal_version,
            "features": candidate.features,
            "trade_plan": trade_plan_to_dict(candidate.trade_plan),
        }

    def news_to_dict(news: DiscoveryNews) -> Dict[str, Any]:
        return {
            "news_id": news.news_id,
            "title": news.title,
            "released_at": news.released_at.isoformat(),
            "source": news.source,
            "url": news.url,
            "tags": news.tags,
            "important": news.important,
            "event_type": news.event_type,
            "sentiment": news.sentiment,
            "industries": news.industries,
        }

    return {
        "generated_at": result.generated_at.isoformat(),
        "source": result.source,
        "feed_mode": result.feed_mode,
        "news_count": result.news_count,
        "total_news_count": result.total_news_count,
        "candidate_count": result.candidate_count,
        "next_timestamp": result.next_timestamp,
        "signal_version": result.signal_version,
        "candidates": [candidate_to_dict(c) for c in result.candidates],
        "news": [news_to_dict(n) for n in result.news],
        "warnings": result.warnings,
    }
