from datetime import datetime
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace

from data_provider.realtime_types import RealtimeSource, UnifiedRealtimeQuote
from src.news_intel.discovery import (
    DiscoveryCandidate,
    NewsDrivenDiscoveryService,
    StockRef,
    discovery_result_to_dict,
)
from src.news_intel.fastbull_client import FastBullNewsBundle, FastBullNewsItem
from src.news_intel.fastbull_store import FastBullNewsStore
from src.services import name_to_code_resolver


AI_INDUSTRY = "\u4eba\u5de5\u667a\u80fd"
KEWEIER = "\u79d1\u5a01\u5c14"
ZHONGXIN = "\u4e2d\u82af\u56fd\u9645"


class FakeFastBullClient:
    def fetch_bundle(self, **kwargs):
        return FastBullNewsBundle(
            items=[
                FastBullNewsItem(
                    news_id="n1",
                    title=(
                        f"{KEWEIER}\uff1a\u5bf9\u90e8\u5206\u7535\u6e90\u4ea7\u54c1\u4ef7\u683c"
                        "\u8fdb\u884c5%-10%\u4e0d\u7b49\u4e0a\u8c03\u3002"
                    ),
                    released_at=datetime.now(),
                    url="https://example.test/n1",
                ),
                FastBullNewsItem(
                    news_id="n2",
                    title=(
                        "\u7f8e\u80a1\u5b58\u50a8\u3001\u5149\u901a\u4fe1\u3001"
                        "\u534a\u5bfc\u4f53\u80a1\u76d8\u524d\u8d70\u5f3a\u3002"
                    ),
                    released_at=datetime.now(),
                    url="https://example.test/n2",
                    important=True,
                ),
            ],
            timestamp=123,
            page_size=2,
            feed_mode=kwargs.get("feed_mode", "all"),
            locale="cn",
        )


class FakeFetcherManager:
    def get_all_realtime_quotes(self):
        raise AssertionError("Discovery should not require full-market realtime quotes")

    def get_realtime_quote(self, stock_code):
        quotes = {
            "688551": UnifiedRealtimeQuote(
                code="688551",
                name=KEWEIER,
                source=RealtimeSource.FALLBACK,
                price=80.0,
                change_pct=3.2,
                volume_ratio=2.4,
                turnover_rate=5.1,
                high=80.0,
                low=76.5,
                pre_close=77.52,
            ),
            "688981": UnifiedRealtimeQuote(
                code="688981",
                name=ZHONGXIN,
                source=RealtimeSource.FALLBACK,
                price=120.0,
                change_pct=1.1,
                volume_ratio=1.5,
                turnover_rate=2.0,
                high=120.0,
                low=116.0,
                pre_close=118.69,
            ),
        }
        return quotes.get(stock_code)


class FailingFastBullClient:
    def fetch_bundle(self, **kwargs):
        raise AssertionError("FastBull should not be called when local cache has recent news")


def test_news_discovery_maps_company_prefix_and_industry_candidates():
    service = NewsDrivenDiscoveryService(
        config=SimpleNamespace(
            news_discovery_fastbull_locale="cn",
            news_discovery_fastbull_timeout=3,
        ),
        fastbull_client=FakeFastBullClient(),
        fetcher_manager=FakeFetcherManager(),
    )
    service._prefix_ref_cache[KEWEIER] = StockRef(code="688551", name=KEWEIER, source="test")

    result = service.discover(limit=2, top_n=10, include_market=True)

    codes = {candidate.code for candidate in result.candidates}
    assert "688551" in codes
    assert "688981" in codes

    direct = next(candidate for candidate in result.candidates if candidate.code == "688551")
    assert direct.sentiment == "bullish"
    assert direct.price == 80.0
    assert direct.triggers[0].event_type == "price_up"
    assert direct.trade_plan is not None
    assert direct.trade_plan.backtest_signal in {"long", "cash"}
    assert direct.trade_plan.decision_label in {"买", "等", "不买"}
    assert direct.trade_plan.rule_id


def test_news_discovery_does_not_match_ai_inside_english_words():
    service = NewsDrivenDiscoveryService(
        config=SimpleNamespace(
            news_discovery_fastbull_locale="cn",
            news_discovery_fastbull_timeout=3,
        ),
        fastbull_client=FakeFastBullClient(),
        fetcher_manager=FakeFetcherManager(),
    )

    assert AI_INDUSTRY not in service._match_industries("BNB Chain meme token update")
    assert AI_INDUSTRY in service._match_industries(
        "AI\u5927\u6a21\u578b\u5e94\u7528\u6301\u7eed\u6269\u6563"
    )


def test_news_discovery_reads_recent_local_cache_before_fastbull():
    with TemporaryDirectory() as temp_dir:
        store = FastBullNewsStore(f"{temp_dir}/fastbull.json", retention_days=7)
        store.merge_items(
            [
                FastBullNewsItem(
                    news_id="cached-1",
                    title=(
                        "AI\u5927\u6a21\u578b\u5e94\u7528\u6301\u7eed\u6269\u6563\uff0c"
                        "\u7b97\u529b\u4ea7\u4e1a\u94fe\u9700\u6c42\u5347\u6e29\u3002"
                    ),
                    released_at=datetime.now(),
                    url="https://example.test/cached-1",
                ),
                FastBullNewsItem(
                    news_id="cached-2",
                    title=(
                        "\u534a\u5bfc\u4f53\u8bbe\u5907\u56fd\u4ea7\u66ff\u4ee3\u8fdb\u7a0b"
                        "\u52a0\u5feb\uff0c\u82af\u7247\u4ea7\u4e1a\u94fe\u5173\u6ce8"
                        "\u5ea6\u63d0\u5347\u3002"
                    ),
                    released_at=datetime.now(),
                    url="https://example.test/cached-2",
                ),
            ]
        )

        service = NewsDrivenDiscoveryService(
            config=SimpleNamespace(
                news_discovery_fastbull_locale="cn",
                news_discovery_fastbull_timeout=3,
                news_discovery_cache_enabled=True,
                news_discovery_cache_path=f"{temp_dir}/fastbull.json",
                news_discovery_retention_days=7,
            ),
            fastbull_client=FailingFastBullClient(),
            fetcher_manager=FakeFetcherManager(),
            news_store=store,
        )

        result = service.discover(limit=0, top_n=10, include_market=False)

        assert result.source == "fastbull_cache"
        assert result.news_count == 2
        assert result.total_news_count == 2
        assert any(candidate.code == "603019" for candidate in result.candidates)


def test_exact_name_resolver_uses_cached_exact_mapping():
    old_cache = name_to_code_resolver._akshare_cache
    try:
        name_to_code_resolver._akshare_cache = (time.time(), {KEWEIER: "688551"})

        assert name_to_code_resolver.resolve_name_to_code_exact(KEWEIER) == "688551"
        assert name_to_code_resolver.resolve_name_to_code_exact("\u4e0d\u5b58\u5728\u516c\u53f8") is None
    finally:
        name_to_code_resolver._akshare_cache = old_cache


def test_candidate_display_score_is_normalized_to_100():
    assert NewsDrivenDiscoveryService._normalize_candidate_score(0) == 0.0
    assert 0 < NewsDrivenDiscoveryService._normalize_candidate_score(50) < 100
    assert NewsDrivenDiscoveryService._normalize_candidate_score(350) < 100


def test_tencent_batch_quote_parser_uses_high_low_fields():
    fields = ["0"] * 50
    fields[1] = "\u4e2d\u56fd\u77f3\u6cb9"
    fields[2] = "601857"
    fields[3] = "9.26"
    fields[4] = "9.13"
    fields[5] = "9.18"
    fields[6] = "2172820"
    fields[31] = "0.13"
    fields[32] = "1.42"
    fields[33] = "9.53"
    fields[34] = "9.15"
    fields[35] = "9.26/2172820/2026853757"
    fields[38] = "0.13"
    fields[43] = "4.16"
    fields[44] = "14993.98"
    fields[45] = "16947.74"
    fields[46] = "1.07"
    fields[49] = "1.52"
    payload = f'v_sh601857="{"~".join(fields)}"'

    quote = NewsDrivenDiscoveryService._parse_tencent_quote_payload(payload, {"sh601857": "601857"})

    assert quote is not None
    assert quote.price == 9.26
    assert quote.high == 9.53
    assert quote.low == 9.15


def test_high_score_quote_confirmed_candidate_gets_breakout_buy_point():
    service = NewsDrivenDiscoveryService(
        config=SimpleNamespace(
            news_discovery_fastbull_locale="cn",
            news_discovery_fastbull_timeout=3,
        ),
        fastbull_client=FakeFastBullClient(),
        fetcher_manager=FakeFetcherManager(),
    )
    candidate = DiscoveryCandidate(
        code="688551",
        name=KEWEIER,
        score=82.0,
        raw_score=230.0,
        sentiment="bullish",
        action="focus",
        confidence=0.82,
        reason="test",
        price=80.0,
        change_pct=3.2,
        volume_ratio=2.4,
        turnover_rate=5.1,
        high=80.0,
        low=76.5,
        pre_close=77.52,
    )

    plan = service._build_trade_plan(candidate)

    assert plan.backtest_signal == "long"
    assert plan.decision_signal == "buy"
    assert plan.decision_label == "买"
    assert plan.is_actionable is True
    assert plan.entry_signal == "buy_breakout"
    assert plan.rule_id == "news_breakout_confirmed_v1"
    assert plan.entry_low is not None
    assert plan.entry_high is not None
    assert plan.trigger_price is not None
    assert plan.stop_loss is not None
    assert plan.take_profit is not None
    assert plan.position_pct > 0


def test_discovery_trade_plan_is_backtest_ready_in_api_payload():
    service = NewsDrivenDiscoveryService(
        config=SimpleNamespace(
            news_discovery_fastbull_locale="cn",
            news_discovery_fastbull_timeout=3,
        ),
        fastbull_client=FakeFastBullClient(),
        fetcher_manager=FakeFetcherManager(),
    )
    service._prefix_ref_cache[KEWEIER] = StockRef(code="688551", name=KEWEIER, source="test")

    result = service.discover(limit=2, top_n=10, include_market=True)
    payload = discovery_result_to_dict(result)
    direct = next(candidate for candidate in payload["candidates"] if candidate["code"] == "688551")
    trade_plan = direct["trade_plan"]

    assert trade_plan["backtest_signal"] in {"long", "cash"}
    assert trade_plan["decision_label"] in {"买", "等", "不买"}
    assert "is_actionable" in trade_plan
    assert trade_plan["rule_id"]
    assert "entry_low" in trade_plan
    assert "entry_high" in trade_plan
    assert "trigger_price" in trade_plan
    assert "stop_loss" in trade_plan
    assert "take_profit" in trade_plan
    assert "position_pct" in trade_plan
