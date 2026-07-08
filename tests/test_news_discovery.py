from datetime import datetime
import json
import os
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace

import pandas as pd
from data_provider.realtime_types import RealtimeSource, UnifiedRealtimeQuote
from src.config import Config
from src.news_intel.data_quality_audit import DataQualityAuditService
from src.news_intel.discovery_backtest import DiscoveryBacktestService
from src.news_intel.discovery_dashboard import DiscoveryResearchDashboardService
from src.news_intel.discovery import (
    DiscoveryCandidate,
    NewsDrivenDiscoveryService,
    StockRef,
    discovery_result_to_dict,
)
from src.news_intel.fastbull_client import FastBullNewsBundle, FastBullNewsItem
from src.news_intel.fastbull_store import FastBullNewsStore
from src.news_intel.discovery_snapshot_store import DiscoverySignalSnapshotStore
from src.storage import DatabaseManager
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


def test_concept_chain_candidate_waits_without_quality_filters():
    service = NewsDrivenDiscoveryService(
        config=SimpleNamespace(
            news_discovery_fastbull_locale="cn",
            news_discovery_fastbull_timeout=3,
        ),
        fastbull_client=FakeFastBullClient(),
        fetcher_manager=FakeFetcherManager(),
    )
    candidate = DiscoveryCandidate(
        code="603019",
        name="\u4e2d\u79d1\u66d9\u5149",
        score=86.0,
        raw_score=300.0,
        sentiment="bullish",
        action="focus",
        confidence=0.86,
        reason="test",
        price=80.0,
        change_pct=2.5,
        volume_ratio=1.0,
        turnover_rate=0.6,
        high=80.0,
        low=77.0,
        pre_close=78.05,
        mapping_source="concept",
        mapping_confidence=0.45,
    )

    plan = service._build_trade_plan(candidate)

    assert plan.decision_signal == "wait_filter"
    assert plan.decision_label == "等"
    assert plan.is_actionable is False


def test_concept_chain_candidate_can_buy_when_all_filters_pass():
    service = NewsDrivenDiscoveryService(
        config=SimpleNamespace(
            news_discovery_fastbull_locale="cn",
            news_discovery_fastbull_timeout=3,
        ),
        fastbull_client=FakeFastBullClient(),
        fetcher_manager=FakeFetcherManager(),
    )
    candidate = DiscoveryCandidate(
        code="603019",
        name="\u4e2d\u79d1\u66d9\u5149",
        score=86.0,
        raw_score=300.0,
        sentiment="bullish",
        action="focus",
        confidence=0.86,
        reason="test",
        price=80.0,
        change_pct=2.5,
        volume_ratio=1.7,
        turnover_rate=2.0,
        high=80.0,
        low=77.0,
        pre_close=78.05,
        mapping_source="concept",
        mapping_confidence=0.45,
        technical_context={
            "trend_score": 72.0,
            "position_score": 70.0,
            "price_vs_ma5_pct": 2.0,
        },
        market_filter={
            "market_score": 68.0,
            "sector_score": 75.0,
            "liquidity_score": 80.0,
            "composite_score": 72.0,
        },
    )

    plan = service._build_trade_plan(candidate)

    assert plan.decision_signal == "buy"
    assert plan.decision_label == "买"
    assert plan.is_actionable is True


def test_discovery_snapshot_store_persists_backtest_fields():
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

    with TemporaryDirectory() as temp_dir:
        old_db_path = os.environ.get("DATABASE_PATH")
        os.environ["DATABASE_PATH"] = f"{temp_dir}/discovery_store.db"
        Config._instance = None
        DatabaseManager.reset_instance()
        try:
            store = DiscoverySignalSnapshotStore(f"{temp_dir}/snapshots.jsonl")
            written = store.append_result(result)
            rows = store.load_recent(days=7, limit=100)
        finally:
            DatabaseManager.reset_instance()
            Config._instance = None
            if old_db_path is None:
                os.environ.pop("DATABASE_PATH", None)
            else:
                os.environ["DATABASE_PATH"] = old_db_path

    assert written == len(result.candidates)
    direct = next(row for row in rows if row["code"] == "688551")
    assert direct["signal_version"] == NewsDrivenDiscoveryService.SIGNAL_VERSION
    assert direct["generated_at"]
    assert direct["news_ids"]
    assert direct["features"]["trade_plan"]["rule_id"] == direct["rule_id"]
    assert direct["quote"]["price"] == 80.0
    assert direct["rule_id"]
    assert "entry_low" in direct
    assert "entry_high" in direct
    assert "stop_loss" in direct
    assert "take_profit" in direct
    assert "score" in direct


def test_discovery_snapshot_store_ignores_duplicate_legacy_rows():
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

    with TemporaryDirectory() as temp_dir:
        old_db_path = os.environ.get("DATABASE_PATH")
        os.environ["DATABASE_PATH"] = f"{temp_dir}/discovery_store.db"
        Config._instance = None
        DatabaseManager.reset_instance()
        legacy_path = f"{temp_dir}/legacy_snapshots.jsonl"
        try:
            helper_store = DiscoverySignalSnapshotStore(legacy_path)
            legacy_row = helper_store._candidate_record(result, result.candidates[0])
            with open(legacy_path, "w", encoding="utf-8") as handle:
                line = json.dumps(legacy_row, ensure_ascii=False)
                handle.write(f"{line}\n{line}\n")

            store = DiscoverySignalSnapshotStore(legacy_path)
            first_rows = store.load_recent(days=7, limit=100)
            second_rows = store.load_recent(days=7, limit=100)
        finally:
            DatabaseManager.reset_instance()
            Config._instance = None
            if old_db_path is None:
                os.environ.pop("DATABASE_PATH", None)
            else:
                os.environ["DATABASE_PATH"] = old_db_path

    assert len(first_rows) == 1
    assert len(second_rows) == 1
    assert first_rows[0]["signal_key"] == second_rows[0]["signal_key"]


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
    assert direct["signal_version"] == NewsDrivenDiscoveryService.SIGNAL_VERSION
    assert "features" in direct
    assert "mapping_source" in direct
    assert "mapping_confidence" in direct
    assert "technical_context" in direct
    assert "market_filter" in direct
    assert "entry_low" in trade_plan
    assert "entry_high" in trade_plan
    assert "trigger_price" in trade_plan
    assert "stop_loss" in trade_plan
    assert "take_profit" in trade_plan
    assert "position_pct" in trade_plan


def test_data_quality_audit_service_aggregates_daily_metrics():
    with TemporaryDirectory() as temp_dir:
        old_db_path = os.environ.get("DATABASE_PATH")
        os.environ["DATABASE_PATH"] = f"{temp_dir}/audit_store.db"
        Config._instance = None
        DatabaseManager.reset_instance()
        try:
            service = DataQualityAuditService()
            service.record_summary(
                audit_date=datetime(2026, 7, 8).date(),
                scope="news_discovery",
                provider="realtime_quote",
                dataset="candidate_quote",
                total_checked=3,
                success_count=2,
                failure_count=1,
                missing_count=1,
                anomaly_high_low_count=1,
                zero_amount_count=1,
                details={"sources": {"tencent": 2}},
            )
            service.record_summary(
                audit_date=datetime(2026, 7, 8).date(),
                scope="news_discovery",
                provider="realtime_quote",
                dataset="candidate_quote",
                total_checked=2,
                success_count=1,
                failure_count=1,
                details={"sources": {"fallback": 1}},
            )
            rows = service.list_recent(scope="news_discovery", days=7)
        finally:
            DatabaseManager.reset_instance()
            Config._instance = None
            if old_db_path is None:
                os.environ.pop("DATABASE_PATH", None)
            else:
                os.environ["DATABASE_PATH"] = old_db_path

    assert len(rows) == 1
    row = rows[0]
    assert row["total_checked"] == 5
    assert row["success_count"] == 3
    assert row["failure_count"] == 2
    assert row["failure_rate"] == 40.0
    assert row["anomaly_high_low_count"] == 1
    assert row["details"]["sources"]["tencent"] == 2
    assert row["details"]["sources"]["fallback"] == 1


def test_discovery_dashboard_service_groups_effectiveness_metrics():
    class StubSnapshotStore:
        def load_recent(self, **kwargs):
            return [
                {"generated_at": datetime.now().isoformat(), "decision_signal": "buy"},
                {"generated_at": datetime.now().isoformat(), "decision_signal": "wait_breakout"},
                {"generated_at": datetime.now().isoformat(), "decision_signal": "avoid"},
            ]

    class StubBacktestService:
        def run_backtest(self, **kwargs):
            return {
                "engine_version": "discovery_v3",
                "snapshot_count": 3,
                "deduped_snapshot_count": 2,
                "duplicate_dropped_count": 1,
                "evaluated_count": 2,
                "completed_count": 2,
                "accepted_count": 1,
                "horizon_days": 5,
                "assumptions": {"entry_delay_days": 1, "fill_mode": "trigger"},
                "status_counts": {"completed": 2},
                "portfolio_summary": {"accepted_signals": 1, "rejected_signals": 0},
                "rule_summaries": [{"rule_id": "rule_a", "signals": 2, "win_rate": 50.0}],
                "items": [
                    {
                        "status": "completed",
                        "event_types": ["order", "policy"],
                        "mapping_source": "direct_stock",
                        "simulated_return_pct": 2.5,
                    },
                    {
                        "status": "completed",
                        "event_types": ["order"],
                        "mapping_source": "concept",
                        "simulated_return_pct": -1.0,
                    },
                ],
            }

    service = DiscoveryResearchDashboardService(
        config=SimpleNamespace(news_discovery_snapshot_path="unused"),
        snapshot_store=StubSnapshotStore(),
        backtest_service=StubBacktestService(),
    )
    payload = service.build_dashboard(days=30, limit=100, horizon_days=5)

    assert payload["today_signal_count"] == 3
    distribution = {item["bucket"]: item["count"] for item in payload["today_decision_distribution"]}
    assert distribution == {"buy": 1, "wait": 1, "avoid": 1}
    assert payload["backtest_overview"]["engine_version"] == "discovery_v3"
    assert payload["backtest_overview"]["deduped_snapshot_count"] == 2
    assert payload["portfolio_summary"]["accepted_signals"] == 1
    event_rows = {item["key"]: item for item in payload["event_type_effectiveness"]}
    assert event_rows["order"]["signals"] == 2
    assert event_rows["policy"]["signals"] == 1
    mapping_rows = {item["key"]: item for item in payload["mapping_source_effectiveness"]}
    assert mapping_rows["concept"]["false_positive_rate"] == 100.0


def test_discovery_backtest_prefetches_daily_bars_per_code():
    class StubSnapshotStore:
        def load_recent(self, **kwargs):
            return [
                {
                    "generated_at": "2026-07-01T09:31:00",
                    "signal_version": "discovery_signal_v2",
                    "code": "600001",
                    "name": "Alpha",
                    "rule_id": "rule_a",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 72.0,
                    "raw_score": 180.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["order"],
                    "backtest_signal": "long",
                    "entry_low": 10.0,
                    "entry_high": 10.2,
                    "planned_entry_price": 10.1,
                    "trigger_price": 10.2,
                    "stop_loss": 9.6,
                    "take_profit": 11.0,
                    "valid_for_days": 3,
                    "position_pct": 20,
                    "sectors": ["Bank"],
                },
                {
                    "generated_at": "2026-07-03T09:31:00",
                    "signal_version": "discovery_signal_v2",
                    "code": "600001",
                    "name": "Alpha",
                    "rule_id": "rule_a",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 75.0,
                    "raw_score": 188.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["order"],
                    "backtest_signal": "long",
                    "entry_low": 10.1,
                    "entry_high": 10.3,
                    "planned_entry_price": 10.2,
                    "trigger_price": 10.3,
                    "stop_loss": 9.7,
                    "take_profit": 11.1,
                    "valid_for_days": 3,
                    "position_pct": 20,
                    "sectors": ["Bank"],
                },
            ]

    class StubFetcherManager:
        def __init__(self):
            self.calls = []

        def get_daily_data(self, code, start_date=None, end_date=None, days=None):
            self.calls.append((code, start_date, end_date, days))
            df = pd.DataFrame(
                [
                    {"date": "2026-07-01", "open": 10.05, "high": 10.30, "low": 9.95, "close": 10.20},
                    {"date": "2026-07-02", "open": 10.18, "high": 10.60, "low": 10.10, "close": 10.45},
                    {"date": "2026-07-03", "open": 10.28, "high": 10.55, "low": 10.15, "close": 10.40},
                    {"date": "2026-07-04", "open": 10.42, "high": 10.90, "low": 10.35, "close": 10.82},
                    {"date": "2026-07-05", "open": 10.85, "high": 11.05, "low": 10.70, "close": 10.96},
                    {"date": "2026-07-06", "open": 10.98, "high": 11.20, "low": 10.88, "close": 11.08},
                ]
            )
            return df, "stub"

    fetcher = StubFetcherManager()
    service = DiscoveryBacktestService(
        config=SimpleNamespace(news_discovery_snapshot_path="unused"),
        snapshot_store=StubSnapshotStore(),
        fetcher_manager=fetcher,
    )

    payload = service.run_backtest(days=30, horizon_days=3, limit=10, actionable_only=False)

    assert payload["evaluated_count"] == 2
    assert len(fetcher.calls) == 1


def test_discovery_backtest_skips_pending_forward_window():
    class StubSnapshotStore:
        def load_recent(self, **kwargs):
            return [
                {
                    "generated_at": datetime.now().replace(hour=9, minute=31, second=0, microsecond=0).isoformat(),
                    "signal_version": "discovery_signal_v2",
                    "code": "600001",
                    "name": "Alpha",
                    "rule_id": "rule_a",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 72.0,
                    "raw_score": 180.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["order"],
                    "backtest_signal": "long",
                    "entry_low": 10.0,
                    "entry_high": 10.2,
                    "planned_entry_price": 10.1,
                    "trigger_price": 10.2,
                    "stop_loss": 9.6,
                    "take_profit": 11.0,
                    "valid_for_days": 3,
                    "position_pct": 20,
                    "sectors": ["Bank"],
                }
            ]

    class StubFetcherManager:
        def __init__(self):
            self.calls = 0

        def get_daily_data(self, code, start_date=None, end_date=None, days=None):
            self.calls += 1
            raise AssertionError("Pending forward window should not request daily data")

    fetcher = StubFetcherManager()
    service = DiscoveryBacktestService(
        config=SimpleNamespace(news_discovery_snapshot_path="unused"),
        snapshot_store=StubSnapshotStore(),
        fetcher_manager=fetcher,
    )

    payload = service.run_backtest(days=30, horizon_days=5, limit=10, actionable_only=False)

    assert payload["evaluated_count"] == 1
    assert payload["items"][0]["status"] == "pending_forward_window"
    assert fetcher.calls == 0


def test_discovery_backtest_applies_t_plus_one_costs_and_same_day_dedup():
    class StubSnapshotStore:
        def load_recent(self, **kwargs):
            return [
                {
                    "signal_key": "dup-older",
                    "generated_at": "2026-06-08T09:31:00",
                    "signal_version": "discovery_signal_v2",
                    "code": "600001",
                    "name": "Alpha",
                    "rule_id": "rule_a",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 72.0,
                    "raw_score": 180.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["order"],
                    "backtest_signal": "long",
                    "entry_low": 10.0,
                    "entry_high": 10.2,
                    "planned_entry_price": 10.1,
                    "stop_loss": 9.6,
                    "take_profit": 11.0,
                    "valid_for_days": 2,
                    "is_actionable": True,
                    "position_pct": 20,
                    "sectors": ["Energy"],
                },
                {
                    "signal_key": "dup-newer-stronger",
                    "generated_at": "2026-06-08T10:10:00",
                    "signal_version": "discovery_signal_v2",
                    "code": "600001",
                    "name": "Alpha",
                    "rule_id": "rule_a",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 81.0,
                    "raw_score": 220.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["order"],
                    "backtest_signal": "long",
                    "entry_low": 10.0,
                    "entry_high": 10.2,
                    "planned_entry_price": 10.1,
                    "stop_loss": 9.6,
                    "take_profit": 11.0,
                    "valid_for_days": 2,
                    "is_actionable": True,
                    "position_pct": 20,
                    "sectors": ["Energy"],
                },
            ]

    class StubFetcherManager:
        def get_daily_data(self, code, **kwargs):
            return (
                pd.DataFrame(
                    [
                        {"date": "2026-06-08", "open": 10.0, "high": 10.2, "low": 9.8, "close": 10.0},
                        {"date": "2026-06-09", "open": 10.1, "high": 10.4, "low": 9.95, "close": 10.2},
                        {"date": "2026-06-10", "open": 10.6, "high": 11.1, "low": 10.5, "close": 11.0},
                        {"date": "2026-06-11", "open": 10.9, "high": 11.0, "low": 10.7, "close": 10.8},
                    ]
                ),
                "stub",
            )

    service = DiscoveryBacktestService(
        config=SimpleNamespace(news_discovery_snapshot_path="unused"),
        snapshot_store=StubSnapshotStore(),
        fetcher_manager=StubFetcherManager(),
    )
    payload = service.run_backtest(days=30, horizon_days=2, limit=10, actionable_only=False)

    assert payload["engine_version"] == "discovery_v3"
    assert payload["snapshot_count"] == 2
    assert payload["deduped_snapshot_count"] == 1
    assert payload["duplicate_dropped_count"] == 1
    assert payload["accepted_count"] == 1
    assert payload["assumptions"]["entry_delay_days"] == 1
    assert payload["status_counts"]["completed"] == 1
    assert payload["portfolio_summary"]["accepted_signals"] == 1

    item = payload["items"][0]
    assert item["signal_key"] == "dup-newer-stronger"
    assert item["entry_date"] == "2026-06-09"
    assert item["exit_reason"] == "take_profit"
    assert item["holding_days"] == 1
    assert item["portfolio_included"] is True
    assert item["allocated_position_pct"] == 20
    assert item["gross_return_pct"] is not None
    assert item["simulated_return_pct"] is not None
    assert item["cost_drag_pct"] is not None
    assert item["simulated_return_pct"] < item["gross_return_pct"]

    summary = payload["rule_summaries"][0]
    assert summary["rule_id"] == "rule_a"
    assert summary["signals"] == 1
    assert summary["accepted_signals"] == 1
    assert summary["filled_rate"] == 100.0
    assert summary["avg_cost_drag_pct"] is not None


def test_discovery_backtest_respects_signal_expiry_window():
    class StubSnapshotStore:
        def load_recent(self, **kwargs):
            return [
                {
                    "signal_key": "exp-1",
                    "generated_at": "2026-06-08T10:10:00",
                    "signal_version": "discovery_signal_v2",
                    "code": "600002",
                    "name": "Beta",
                    "rule_id": "rule_breakout",
                    "entry_signal": "buy_breakout",
                    "decision_signal": "buy",
                    "score": 84.0,
                    "raw_score": 240.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["breakthrough"],
                    "backtest_signal": "long",
                    "entry_low": 10.2,
                    "entry_high": 10.4,
                    "trigger_price": 10.5,
                    "planned_entry_price": 10.5,
                    "stop_loss": 9.8,
                    "take_profit": 11.2,
                    "valid_for_days": 1,
                    "is_actionable": True,
                }
            ]

    class StubFetcherManager:
        def get_daily_data(self, code, **kwargs):
            return (
                pd.DataFrame(
                    [
                        {"date": "2026-06-08", "open": 10.0, "high": 10.1, "low": 9.9, "close": 10.0},
                        {"date": "2026-06-09", "open": 10.2, "high": 10.4, "low": 10.0, "close": 10.3},
                        {"date": "2026-06-10", "open": 10.4, "high": 10.7, "low": 10.3, "close": 10.6},
                    ]
                ),
                "stub",
            )

    service = DiscoveryBacktestService(
        config=SimpleNamespace(news_discovery_snapshot_path="unused"),
        snapshot_store=StubSnapshotStore(),
        fetcher_manager=StubFetcherManager(),
    )
    payload = service.run_backtest(days=30, horizon_days=2, limit=10, actionable_only=False)

    assert payload["items"][0]["status"] == "expired_not_filled"
    assert payload["items"][0]["signal_expiry_days"] == 1
    assert payload["status_counts"]["expired_not_filled"] == 1


def test_discovery_backtest_supports_next_open_fill_mode_override():
    class StubSnapshotStore:
        def load_recent(self, **kwargs):
            return [
                {
                    "signal_key": "next-open-1",
                    "generated_at": "2026-06-08T10:10:00",
                    "signal_version": "discovery_signal_v2",
                    "code": "600003",
                    "name": "Gamma",
                    "rule_id": "rule_breakout",
                    "entry_signal": "buy_breakout",
                    "decision_signal": "buy",
                    "score": 88.0,
                    "raw_score": 280.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["breakthrough"],
                    "backtest_signal": "long",
                    "entry_low": 10.2,
                    "entry_high": 10.4,
                    "trigger_price": 10.5,
                    "planned_entry_price": 10.5,
                    "stop_loss": 9.8,
                    "take_profit": 11.2,
                    "valid_for_days": 2,
                    "is_actionable": True,
                }
            ]

    class StubFetcherManager:
        def get_daily_data(self, code, **kwargs):
            return (
                pd.DataFrame(
                    [
                        {"date": "2026-06-08", "open": 10.0, "high": 10.1, "low": 9.9, "close": 10.0},
                        {"date": "2026-06-09", "open": 10.2, "high": 10.6, "low": 10.1, "close": 10.5},
                        {"date": "2026-06-10", "open": 10.8, "high": 11.3, "low": 10.7, "close": 11.1},
                        {"date": "2026-06-11", "open": 11.0, "high": 11.2, "low": 10.9, "close": 11.0},
                    ]
                ),
                "stub",
            )

    service = DiscoveryBacktestService(
        config=SimpleNamespace(news_discovery_snapshot_path="unused"),
        snapshot_store=StubSnapshotStore(),
        fetcher_manager=StubFetcherManager(),
    )
    payload = service.run_backtest(
        days=30,
        horizon_days=2,
        limit=10,
        actionable_only=False,
        fill_mode="next_open",
        min_hold_days=0,
    )

    item = payload["items"][0]
    assert payload["assumptions"]["fill_mode"] == "next_open"
    assert item["status"] == "completed"
    assert item["entry_date"] == "2026-06-10"
    assert item["entry_price"] == 10.8
    assert item["fill_reason"] == "next_open_fill"


def test_discovery_backtest_blocks_entry_on_locked_limit_up():
    class StubSnapshotStore:
        def load_recent(self, **kwargs):
            return [
                {
                    "signal_key": "limit-up-1",
                    "generated_at": "2026-06-08T10:10:00",
                    "signal_version": "discovery_signal_v2",
                    "code": "600004",
                    "name": "Delta",
                    "rule_id": "rule_breakout",
                    "entry_signal": "buy_breakout",
                    "decision_signal": "buy",
                    "score": 89.0,
                    "raw_score": 290.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["breakthrough"],
                    "backtest_signal": "long",
                    "entry_low": 10.0,
                    "entry_high": 10.2,
                    "trigger_price": 10.5,
                    "planned_entry_price": 10.5,
                    "stop_loss": 9.8,
                    "take_profit": 11.4,
                    "valid_for_days": 1,
                    "position_pct": 20,
                    "is_actionable": True,
                }
            ]

    class StubFetcherManager:
        def get_daily_data(self, code, **kwargs):
            return (
                pd.DataFrame(
                    [
                        {"date": "2026-06-08", "open": 10.0, "high": 10.1, "low": 9.9, "close": 10.0},
                        {"date": "2026-06-09", "open": 11.0, "high": 11.0, "low": 11.0, "close": 11.0},
                        {"date": "2026-06-10", "open": 11.0, "high": 11.1, "low": 10.8, "close": 10.9},
                    ]
                ),
                "stub",
            )

    service = DiscoveryBacktestService(
        config=SimpleNamespace(news_discovery_snapshot_path="unused"),
        snapshot_store=StubSnapshotStore(),
        fetcher_manager=StubFetcherManager(),
    )
    payload = service.run_backtest(days=30, horizon_days=2, limit=10, actionable_only=False)

    assert payload["items"][0]["status"] == "entry_blocked_limit_up"
    assert payload["status_counts"]["entry_blocked_limit_up"] == 1


def test_discovery_backtest_delays_stop_loss_when_limit_down_prevents_exit():
    class StubSnapshotStore:
        def load_recent(self, **kwargs):
            return [
                {
                    "signal_key": "limit-down-exit-1",
                    "generated_at": "2026-06-08T10:10:00",
                    "signal_version": "discovery_signal_v2",
                    "code": "600005",
                    "name": "Echo",
                    "rule_id": "rule_zone",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 78.0,
                    "raw_score": 210.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["order"],
                    "backtest_signal": "long",
                    "entry_low": 10.0,
                    "entry_high": 10.2,
                    "planned_entry_price": 10.1,
                    "stop_loss": 9.5,
                    "take_profit": 11.2,
                    "valid_for_days": 2,
                    "position_pct": 20,
                    "is_actionable": True,
                }
            ]

    class StubFetcherManager:
        def get_daily_data(self, code, **kwargs):
            return (
                pd.DataFrame(
                    [
                        {"date": "2026-06-08", "open": 10.0, "high": 10.1, "low": 9.9, "close": 10.0},
                        {"date": "2026-06-09", "open": 10.1, "high": 10.3, "low": 9.95, "close": 10.15},
                        {"date": "2026-06-10", "open": 9.14, "high": 9.14, "low": 9.14, "close": 9.14},
                        {"date": "2026-06-11", "open": 8.95, "high": 9.2, "low": 8.9, "close": 9.0},
                    ]
                ),
                "stub",
            )

    service = DiscoveryBacktestService(
        config=SimpleNamespace(news_discovery_snapshot_path="unused"),
        snapshot_store=StubSnapshotStore(),
        fetcher_manager=StubFetcherManager(),
    )
    payload = service.run_backtest(days=30, horizon_days=2, limit=10, actionable_only=False)

    item = payload["items"][0]
    assert item["status"] == "completed"
    assert item["exit_reason"] == "delayed_gap_stop_loss_after_limit_down"
    assert item["exit_date"] == "2026-06-11"
    assert item["first_hit_date"] == "2026-06-10"


def test_discovery_backtest_applies_portfolio_caps_and_loss_streak_reduction():
    class StubSnapshotStore:
        def load_recent(self, **kwargs):
            return [
                {
                    "signal_key": "trade-a",
                    "generated_at": "2026-06-08T09:40:00",
                    "signal_version": "discovery_signal_v2",
                    "code": "600010",
                    "name": "A1",
                    "rule_id": "rule_a",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 82.0,
                    "raw_score": 220.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["order"],
                    "backtest_signal": "long",
                    "entry_low": 10.0,
                    "entry_high": 10.2,
                    "planned_entry_price": 10.1,
                    "stop_loss": 9.6,
                    "take_profit": 11.0,
                    "valid_for_days": 2,
                    "position_pct": 20,
                    "sectors": ["Tech"],
                    "is_actionable": True,
                },
                {
                    "signal_key": "trade-b",
                    "generated_at": "2026-06-09T09:40:00",
                    "signal_version": "discovery_signal_v2",
                    "code": "600011",
                    "name": "A2",
                    "rule_id": "rule_a",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 81.0,
                    "raw_score": 215.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["order"],
                    "backtest_signal": "long",
                    "entry_low": 20.0,
                    "entry_high": 20.2,
                    "planned_entry_price": 20.1,
                    "stop_loss": 19.0,
                    "take_profit": 21.5,
                    "valid_for_days": 2,
                    "position_pct": 20,
                    "sectors": ["Finance"],
                    "is_actionable": True,
                },
                {
                    "signal_key": "trade-c",
                    "generated_at": "2026-06-11T09:40:00",
                    "signal_version": "discovery_signal_v2",
                    "code": "600012",
                    "name": "A3",
                    "rule_id": "rule_a",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 80.0,
                    "raw_score": 210.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["order"],
                    "backtest_signal": "long",
                    "entry_low": 30.0,
                    "entry_high": 30.3,
                    "planned_entry_price": 30.1,
                    "stop_loss": 28.5,
                    "take_profit": 33.0,
                    "valid_for_days": 2,
                    "position_pct": 20,
                    "sectors": ["Tech"],
                    "is_actionable": True,
                },
                {
                    "signal_key": "trade-d",
                    "generated_at": "2026-06-11T10:20:00",
                    "signal_version": "discovery_signal_v2",
                    "code": "600013",
                    "name": "A4",
                    "rule_id": "rule_a",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 79.0,
                    "raw_score": 205.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["order"],
                    "backtest_signal": "long",
                    "entry_low": 40.0,
                    "entry_high": 40.4,
                    "planned_entry_price": 40.1,
                    "stop_loss": 38.0,
                    "take_profit": 44.0,
                    "valid_for_days": 2,
                    "position_pct": 20,
                    "sectors": ["Industry"],
                    "is_actionable": True,
                },
            ]

    price_frames = {
        "600010": pd.DataFrame(
            [
                {"date": "2026-06-08", "open": 10.0, "high": 10.1, "low": 9.9, "close": 10.0},
                {"date": "2026-06-09", "open": 10.1, "high": 10.3, "low": 9.95, "close": 10.0},
                {"date": "2026-06-10", "open": 9.7, "high": 9.8, "low": 9.4, "close": 9.5},
                {"date": "2026-06-11", "open": 9.5, "high": 9.7, "low": 9.3, "close": 9.4},
            ]
        ),
        "600011": pd.DataFrame(
            [
                {"date": "2026-06-09", "open": 20.0, "high": 20.1, "low": 19.9, "close": 20.0},
                {"date": "2026-06-10", "open": 20.1, "high": 20.3, "low": 20.0, "close": 20.0},
                {"date": "2026-06-11", "open": 19.4, "high": 19.6, "low": 18.8, "close": 19.0},
                {"date": "2026-06-12", "open": 19.0, "high": 19.2, "low": 18.9, "close": 19.1},
            ]
        ),
        "600012": pd.DataFrame(
            [
                {"date": "2026-06-11", "open": 30.0, "high": 30.2, "low": 29.8, "close": 30.0},
                {"date": "2026-06-12", "open": 30.1, "high": 30.3, "low": 29.9, "close": 30.0},
                {"date": "2026-06-13", "open": 31.0, "high": 33.2, "low": 30.9, "close": 33.0},
                {"date": "2026-06-14", "open": 33.0, "high": 33.1, "low": 32.9, "close": 33.0},
            ]
        ),
        "600013": pd.DataFrame(
            [
                {"date": "2026-06-11", "open": 40.0, "high": 40.2, "low": 39.8, "close": 40.0},
                {"date": "2026-06-12", "open": 40.1, "high": 40.4, "low": 39.9, "close": 40.0},
                {"date": "2026-06-13", "open": 40.2, "high": 41.0, "low": 40.1, "close": 40.8},
                {"date": "2026-06-14", "open": 40.9, "high": 41.2, "low": 40.8, "close": 41.0},
            ]
        ),
    }

    class StubFetcherManager:
        def get_daily_data(self, code, **kwargs):
            return price_frames[code], "stub"

    service = DiscoveryBacktestService(
        config=SimpleNamespace(news_discovery_snapshot_path="unused"),
        snapshot_store=StubSnapshotStore(),
        fetcher_manager=StubFetcherManager(),
    )
    payload = service.run_backtest(
        days=30,
        horizon_days=2,
        limit=10,
        actionable_only=False,
        max_new_positions_per_day=1,
        reduce_after_losses=2,
        reduced_position_pct=10,
    )

    rows = {item["signal_key"]: item for item in payload["items"]}
    assert rows["trade-a"]["portfolio_included"] is True
    assert rows["trade-b"]["portfolio_included"] is True
    assert rows["trade-c"]["portfolio_included"] is True
    assert rows["trade-c"]["allocated_position_pct"] == 10
    assert rows["trade-c"]["position_reduced_after_losses"] is True
    assert rows["trade-d"]["portfolio_included"] is False
    assert rows["trade-d"]["portfolio_skip_reason"] == "max_new_positions_per_day"
    assert payload["portfolio_summary"]["accepted_signals"] == 3
    assert payload["portfolio_summary"]["status_counts"]["max_new_positions_per_day"] == 1


def test_discovery_backtest_uses_nested_time_stop_rule():
    class StubSnapshotStore:
        def load_recent(self, **kwargs):
            return [
                {
                    "signal_key": "time-stop-1",
                    "generated_at": "2026-06-07T10:10:00",
                    "signal_version": "discovery_signal_v3",
                    "code": "600020",
                    "name": "TimeStop",
                    "rule_id": "rule_time_stop",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 83.0,
                    "raw_score": 240.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["order"],
                    "backtest_signal": "long",
                    "entry_low": 10.0,
                    "entry_high": 10.2,
                    "planned_entry_price": 10.1,
                    "stop_loss": 9.4,
                    "take_profit": 11.5,
                    "valid_for_days": 4,
                    "position_pct": 20,
                    "sectors": ["Tech"],
                    "is_actionable": True,
                    "features": {
                        "trade_plan": {
                            "time_stop_days": 2,
                            "signal_invalidation_price": 9.8,
                            "weak_market_action": "normal",
                            "weak_market_position_pct": 20,
                            "exit_rule_id": "zone_exit_v2",
                        }
                    },
                }
            ]

    class StubFetcherManager:
        def get_daily_data(self, code, **kwargs):
            return (
                pd.DataFrame(
                    [
                        {"date": "2026-06-07", "open": 10.0, "high": 10.1, "low": 9.9, "close": 10.0},
                        {"date": "2026-06-08", "open": 10.0, "high": 10.15, "low": 9.98, "close": 10.1},
                        {"date": "2026-06-09", "open": 10.1, "high": 10.2, "low": 10.0, "close": 10.05},
                        {"date": "2026-06-10", "open": 10.0, "high": 10.1, "low": 9.95, "close": 10.0},
                    ]
                ),
                "stub",
            )

    service = DiscoveryBacktestService(
        config=SimpleNamespace(news_discovery_snapshot_path="unused"),
        snapshot_store=StubSnapshotStore(),
        fetcher_manager=StubFetcherManager(),
    )
    payload = service.run_backtest(days=30, horizon_days=5, limit=10, actionable_only=False)

    item = payload["items"][0]
    assert item["status"] == "completed"
    assert item["exit_reason"] == "time_stop"
    assert item["exit_date"] == "2026-06-10"
    assert item["time_stop_days"] == 2
    assert item["signal_invalidation_rule"] == "close_below_entry_low"
    assert item["signal_invalidation_price"] == 9.8


def test_discovery_backtest_exits_on_signal_invalidation_close():
    class StubSnapshotStore:
        def load_recent(self, **kwargs):
            return [
                {
                    "signal_key": "invalidate-1",
                    "generated_at": "2026-06-07T10:10:00",
                    "signal_version": "discovery_signal_v3",
                    "code": "600021",
                    "name": "Invalidate",
                    "rule_id": "rule_invalidate",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 82.0,
                    "raw_score": 235.0,
                    "mapping_source": "direct_stock",
                    "event_types": ["order"],
                    "backtest_signal": "long",
                    "entry_low": 10.0,
                    "entry_high": 10.2,
                    "planned_entry_price": 10.1,
                    "stop_loss": 9.2,
                    "take_profit": 11.4,
                    "valid_for_days": 5,
                    "position_pct": 20,
                    "sectors": ["Tech"],
                    "is_actionable": True,
                    "features": {
                        "trade_plan": {
                            "time_stop_days": 5,
                            "signal_invalidation_price": 9.8,
                            "weak_market_action": "normal",
                            "weak_market_position_pct": 20,
                            "exit_rule_id": "zone_exit_v2",
                        }
                    },
                }
            ]

    class StubFetcherManager:
        def get_daily_data(self, code, **kwargs):
            return (
                pd.DataFrame(
                    [
                        {"date": "2026-06-07", "open": 10.0, "high": 10.1, "low": 9.9, "close": 10.0},
                        {"date": "2026-06-08", "open": 10.0, "high": 10.2, "low": 9.98, "close": 10.1},
                        {"date": "2026-06-09", "open": 9.9, "high": 10.0, "low": 9.6, "close": 9.7},
                        {"date": "2026-06-10", "open": 9.7, "high": 9.9, "low": 9.5, "close": 9.8},
                    ]
                ),
                "stub",
            )

    service = DiscoveryBacktestService(
        config=SimpleNamespace(news_discovery_snapshot_path="unused"),
        snapshot_store=StubSnapshotStore(),
        fetcher_manager=StubFetcherManager(),
    )
    payload = service.run_backtest(days=30, horizon_days=5, limit=10, actionable_only=False)

    item = payload["items"][0]
    assert item["status"] == "completed"
    assert item["exit_reason"] == "signal_invalidation_close"
    assert item["exit_date"] == "2026-06-09"
    assert item["signal_invalidation_price"] == 9.8
    assert item["first_hit"] == "signal_invalidation"


def test_discovery_backtest_applies_weak_market_portfolio_caps():
    class StubSnapshotStore:
        def load_recent(self, **kwargs):
            return [
                {
                    "signal_key": "weak-1",
                    "generated_at": "2026-06-07T10:10:00",
                    "signal_version": "discovery_signal_v3",
                    "code": "600030",
                    "name": "WeakOne",
                    "rule_id": "rule_weak",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 84.0,
                    "raw_score": 245.0,
                    "mapping_source": "concept",
                    "event_types": ["policy"],
                    "backtest_signal": "long",
                    "entry_low": 10.0,
                    "entry_high": 10.2,
                    "planned_entry_price": 10.1,
                    "stop_loss": 9.4,
                    "take_profit": 11.0,
                    "valid_for_days": 4,
                    "position_pct": 20,
                    "sectors": ["ConceptA"],
                    "is_actionable": True,
                    "market_filter": {
                        "market_trend": "bear",
                        "market_score": 40.0,
                        "sector_score": 42.0,
                        "liquidity_score": 45.0,
                        "composite_score": 41.0,
                    },
                    "features": {
                        "trade_plan": {
                            "weak_market_action": "avoid_new_buy_reduce_existing",
                            "weak_market_position_pct": 8,
                            "time_stop_days": 3,
                            "signal_invalidation_price": 9.5,
                            "exit_rule_id": "weak_exit_v1",
                        }
                    },
                },
                {
                    "signal_key": "weak-2",
                    "generated_at": "2026-06-08T10:10:00",
                    "signal_version": "discovery_signal_v3",
                    "code": "600031",
                    "name": "WeakTwo",
                    "rule_id": "rule_weak",
                    "entry_signal": "buy_zone",
                    "decision_signal": "buy",
                    "score": 83.0,
                    "raw_score": 242.0,
                    "mapping_source": "concept",
                    "event_types": ["policy"],
                    "backtest_signal": "long",
                    "entry_low": 20.0,
                    "entry_high": 20.2,
                    "planned_entry_price": 20.1,
                    "stop_loss": 19.4,
                    "take_profit": 21.0,
                    "valid_for_days": 4,
                    "position_pct": 20,
                    "sectors": ["ConceptA"],
                    "is_actionable": True,
                    "market_filter": {
                        "market_trend": "bear",
                        "market_score": 40.0,
                        "sector_score": 42.0,
                        "liquidity_score": 45.0,
                        "composite_score": 41.0,
                    },
                    "features": {
                        "trade_plan": {
                            "weak_market_action": "avoid_new_buy_reduce_existing",
                            "weak_market_position_pct": 8,
                            "time_stop_days": 3,
                            "signal_invalidation_price": 19.5,
                            "exit_rule_id": "weak_exit_v1",
                        }
                    },
                },
            ]

    class StubFetcherManager:
        def get_daily_data(self, code, **kwargs):
            frames = {
                "600030": pd.DataFrame(
                    [
                        {"date": "2026-06-07", "open": 10.0, "high": 10.1, "low": 9.9, "close": 10.0},
                        {"date": "2026-06-08", "open": 10.0, "high": 10.2, "low": 9.98, "close": 10.1},
                        {"date": "2026-06-09", "open": 10.1, "high": 10.2, "low": 10.0, "close": 10.05},
                        {"date": "2026-06-10", "open": 10.05, "high": 10.15, "low": 10.0, "close": 10.1},
                    ]
                ),
                "600031": pd.DataFrame(
                    [
                        {"date": "2026-06-08", "open": 20.0, "high": 20.1, "low": 19.9, "close": 20.0},
                        {"date": "2026-06-09", "open": 20.0, "high": 20.2, "low": 19.98, "close": 20.1},
                        {"date": "2026-06-10", "open": 20.1, "high": 20.2, "low": 20.0, "close": 20.05},
                        {"date": "2026-06-11", "open": 20.05, "high": 20.15, "low": 20.0, "close": 20.1},
                    ]
                ),
            }
            return frames[code], "stub"

    service = DiscoveryBacktestService(
        config=SimpleNamespace(news_discovery_snapshot_path="unused"),
        snapshot_store=StubSnapshotStore(),
        fetcher_manager=StubFetcherManager(),
    )
    payload = service.run_backtest(
        days=30,
        horizon_days=2,
        limit=10,
        actionable_only=False,
        weak_market_max_total_exposure_pct=5,
        weak_market_max_position_pct=5,
        weak_market_skip_entries=False,
    )

    rows = {item["signal_key"]: item for item in payload["items"]}
    assert rows["weak-1"]["portfolio_included"] is True
    assert rows["weak-1"]["allocated_position_pct"] == 5
    assert rows["weak-1"]["weak_market_applied"] is True
    assert rows["weak-2"]["portfolio_included"] is False
    assert rows["weak-2"]["portfolio_skip_reason"] == "weak_market_max_total_exposure_pct"
    assert payload["portfolio_summary"]["accepted_signals"] == 1
    assert payload["portfolio_summary"]["status_counts"]["weak_market_max_total_exposure_pct"] == 1
