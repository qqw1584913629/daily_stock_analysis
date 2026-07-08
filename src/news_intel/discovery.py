# -*- coding: utf-8 -*-
"""News-driven stock discovery service."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import logging
import math
import random
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from data_provider.base import DataFetcherManager
from data_provider.realtime_types import RealtimeSource, UnifiedRealtimeQuote, safe_float, safe_int
from src.config import Config, get_config
from src.news_intel.fastbull_client import FastBullExpressClient, FastBullNewsItem
from src.news_intel.fastbull_store import FastBullNewsStore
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


class NewsDrivenDiscoveryService:
    """Discover candidate stocks from a high-frequency news feed."""

    SCORE_NORMALIZATION_HALF_LIFE = 50.0
    FOCUS_SCORE_THRESHOLD = 70.0
    OBSERVE_SCORE_THRESHOLD = 40.0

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
        raw_news, total_news_count, next_timestamp, source = self._load_news_for_discovery(
            limit=limit,
            feed_mode=feed_mode,
            timestamp=timestamp,
            warnings=warnings,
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

            for ref, reason, mapping_weight in self._map_news_to_stocks(
                item,
                industries,
                stock_refs,
                allow_prefix_resolver=include_market,
            ):
                self._upsert_candidate(
                    candidate_map=candidate_map,
                    ref=ref,
                    item=item,
                    event=event,
                    reason=reason,
                    mapping_weight=mapping_weight,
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
            )

        for candidate in candidates:
            self._finalize_candidate(candidate)

        candidates.sort(key=lambda c: c.score, reverse=True)
        top_candidates = candidates[:candidate_limit]

        return DiscoveryResult(
            generated_at=datetime.now(),
            source=source,
            feed_mode=feed_mode,
            news_count=len(normalized_news),
            total_news_count=total_news_count,
            candidate_count=len(top_candidates),
            next_timestamp=next_timestamp,
            candidates=top_candidates,
            news=normalized_news,
            warnings=warnings,
        )

    def _load_news_for_discovery(
        self,
        *,
        limit: int,
        feed_mode: str,
        timestamp: Optional[int],
        warnings: List[str],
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
                return scan_items, len(cached_all), None, "fastbull_cache"

            warnings.append("Local FastBull cache was empty; fetched one page to seed it")
            bundle = self.fastbull_client.fetch_bundle(limit=fetch_limit, feed_mode=feed_mode)
            self.news_store.merge_bundle(bundle)
            total_count = self.news_store.count_recent(days=retention_days)
            return bundle.items, total_count, bundle.timestamp, "fastbull_live_seed"

        bundle = self.fastbull_client.fetch_bundle(
            limit=scan_limit or fetch_limit,
            timestamp=timestamp,
            feed_mode=feed_mode,
        )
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
                logger.warning("Realtime quote failed for %s: %s", candidate.code, exc)
                continue

            if quote is None or not quote.has_basic_data():
                failed += 1
                logger.debug("Realtime quote empty for %s", candidate.code)
                continue

            self._apply_quote_confirmation(candidate, quote)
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
    ) -> List[Tuple[StockRef, str, float]]:
        """Map one news item to stock references."""
        text = item.title
        mapped: Dict[str, Tuple[StockRef, str, float]] = {}

        for ref in stock_refs:
            if self._name_mentioned(ref.name, text):
                mapped[ref.code] = (ref, "direct stock mention", 1.0)

        prefix_name = self._extract_prefix_name(text)
        if (
            allow_prefix_resolver
            and prefix_name
            and not any(mapped_ref.name == prefix_name for mapped_ref, _, _ in mapped.values())
        ):
            prefix_ref = self._resolve_prefix_stock_ref(prefix_name)
            if prefix_ref is not None and prefix_ref.code not in mapped:
                mapped[prefix_ref.code] = (prefix_ref, "direct company prefix", 1.0)

        kb_stocks = self.knowledge_base.get_related_stocks(list(industries))
        for stock in kb_stocks:
            code = stock["code"]
            if code not in mapped:
                mapped[code] = (
                    StockRef(
                        code=code,
                        name=stock["name"],
                        source="knowledge_base",
                        weight=float(stock.get("weight", 0.7)),
                    ),
                    "industry knowledge-base match",
                    float(stock.get("weight", 0.7)),
                )

        for industry in industries:
            concept = self.CONCEPT_MAPPING.get(industry)
            if not concept:
                continue
            for stock in concept["stocks"]:
                code = stock["code"]
                if code not in mapped:
                    mapped[code] = (
                        StockRef(
                            code=code,
                            name=stock["name"],
                            source="concept_map",
                            weight=float(stock.get("weight", 0.7)),
                        ),
                        "concept-chain match",
                        float(stock.get("weight", 0.7)),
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
        candidate.score += trigger_weight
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

        top_trigger = candidate.triggers[0] if candidate.triggers else None
        if top_trigger:
            candidate.reason = f"{top_trigger.title} ({top_trigger.reason})"
        else:
            candidate.reason = "Matched from news flow"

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
            current_price=price,
            notes=[
                "Buy only inside the entry zone; do not chase above the upper bound.",
                "Backtest fill rule: low <= entry_high after signal day.",
            ],
        )

    def _complete_trade_plan(
        self,
        *,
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
        current_price: float,
        notes: List[str],
    ) -> TradePlan:
        """Create a trade plan with computed risk/reward."""
        risk_reward = self._risk_reward(planned_entry_price, stop_loss, take_profit)
        decision_signal, decision_label, decision_reason, is_actionable = self._trade_decision(
            entry_signal=entry_signal,
            current_price=current_price,
            entry_low=entry_low,
            entry_high=entry_high,
            trigger_price=trigger_price,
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
            notes=notes,
        )

    @staticmethod
    def _trade_decision(
        *,
        entry_signal: str,
        current_price: float,
        entry_low: float,
        entry_high: float,
        trigger_price: float,
    ) -> Tuple[str, str, str, bool]:
        """Return the immediate buy/wait/avoid decision for the current quote."""
        if entry_low <= current_price <= entry_high:
            if entry_signal == "buy_breakout" and current_price < trigger_price:
                return "wait_breakout", "等", f"等待突破 {trigger_price:.2f}", False
            return "buy", "买", "当前价已在买入区间", True

        if current_price < entry_low:
            if entry_signal == "buy_breakout":
                return "wait_breakout", "等", f"等待突破 {trigger_price:.2f}", False
            return "wait_zone", "等", "等待进入买入区间", False

        return "wait_pullback", "等", "当前价高于买入上限，不追高", False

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
        "candidates": [candidate_to_dict(c) for c in result.candidates],
        "news": [news_to_dict(n) for n in result.news],
        "warnings": result.warnings,
    }
