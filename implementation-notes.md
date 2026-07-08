# 全项目模块重构优化 - 实现说明

## 完成内容

### 已修复的正确性 Bug

1. **板块排名反转** `src/overnight_holding/sector_analyzer.py`
   - `rank = len(sector_rankings) - sector_data.index[0]` 改为 `rank = sector_data.index[0] + 1`
   - 原代码会把最弱板块选为最佳（因为越弱 rank 值越小，代码里选的是最小 rank）

2. **NewsAnalyzer 调用不存在的方法** `src/search_service.py`
   - NewsAnalyzer 调用 `self.search_service.search()` 但 SearchService 没有这个方法
   - 给 SearchService 补了通用的 `search()` 方法，遍历可用 provider 聚合返回结果

3. **Cache time 计算错误** `src/quantitative/data_fetcher.py`
   - `.seconds` 只返回"天以内的秒数"，跨天后就归零了
   - 改为 `.total_seconds()`

### 已修复的架构问题

4. **一夜持股评分权重超限** `src/overnight_holding/screener.py`
   - `_parse_score_weights()` 在归一化之前先注入缺失默认值再统一归一化
   - 之前是归一化后才加默认值，导致权重总和可能 > 1

5. **全市场扫描配置未生效** `src/overnight_holding/screener.py`
   - `scan_and_score_market()` 现在会读取 `market_scan_*` 配置值并暂时替换筛选参数
   - 用 try/finally 保证原夜间持股参数不受影响

### 已完成的架构重构

6. **新建 src/core/signals.py**
   - 全项目统一信号模型：DecisionType、TrendDirection、RiskLevel、MarketRegime、SentimentLabel、StockSignal
   - 包含中文 ↔ 枚举的映射和辅助函数
   - 后续 analyzer/notification/backtest 都可以消费这个模型

7. **拆 main.py CLI 命令模块**
   - 新建 `src/cli/__init__.py`、`src/cli/args.py`
   - 新建 `src/cli/commands/analyze.py`、`serve.py`、`backtest.py`、`market_review.py`、`screening.py`、`schedule.py`
   - `main.py` 从 ~860 行缩减到 ~180 行，仅保留入口分发逻辑
   - 所有原来的 CLI 参数和功能全部保持

8. **统一全市场行情数据获取**
   - `DataFetcherManager.get_all_realtime_quotes()` 新增
   - `multi_factor_screener.py` 删除了 ~70 行重复的 `_get_all_stock_quotes()`，改用统一接口

9. **新建 report_mapper** `src/mappers/report_mapper.py`
   - 统一了 AnalysisReport / ReportMeta / ReportSummary 等的构建逻辑
   - API endpoint 可以直接消费，消除多个 endpoint 之间的 schema mapping 重复

10. **测试基础设施**
    - `pyproject.toml` 添加了 pytest markers 和 ini 配置
    - `tests/conftest.py` 提供共享 env/db/config/auth reset fixture

## 未完成的进一步优化（优先级从高到低）

### 1. 前端 API 层统一

问题：部分 API 用 Axios、部分用原生 fetch（agent stream）、部分返回 camelCase、部分 snake_case、SSE 事件解析在 store 里本地做转换

建议：
- `apiClient.requestJson<T>()` 统一 Axios 端点
- `apiClient.requestStream()` 统一 streaming
- `normalizeApiError()` 统一错误处理
- 所有模块输出 camelCase 类型

### 2. 统一评分/信号语义

`src/core/signals.py` 已经建好了，但还有这些模块在用自己的：
- `src/notification.py` 有自己的信号分类逻辑
- `src/core/backtest_engine.py` 有自己的判断逻辑
- `src/analyzer.py` LLM prompt 定义了自己的区间
- `src/quantitative/` 有自己的得分体系

建议逐步改为统一调用 `signals.py` 里的模型。

### 3. 拆 `src/analyzer.py`

现在这里包含了 LLM router 初始化、prompt 构建、response 解析、完整性检查、默认 fallback 等。建议拆成：
```
src/analysis/llm_client.py
src/analysis/prompt_builder.py
src/analysis/response_parser.py
src/analysis/integrity.py
```

### 4. 拆 `src/notification.py`

现在混了信号分类、Markdown 渲染、微信渲染、图片 fallback、多渠道发送。建议拆成：
```
src/notification/classifier.py
src/notification/renderers/markdown.py
src/notification/renderers/wechat.py
src/notification/transports/email.py
src/notification/transports/wecom.py
```

## 2026-07-06 urgent review fix pass

- Kept the refactored modular CLI as the source of truth. The older inline parser/dispatcher from the merge conflict was not restored into `main.py`.
- Moved the new golden-cross and news-intelligence modes into `src/cli/args.py` plus dedicated command handlers, so new features share the same CLI boundary as existing modes.
- Resolved full-market quote access through `DataFetcherManager.get_all_realtime_quotes()` instead of duplicating AkShare/Tushare parsing inside the overnight screener.
- Preserved the existing same-stock news query behavior by keeping `get_recent_news(code, days, limit)` and gave the news-intel dedupe query a separate hours-based method.
- Fixed runtime-only failures that syntax checks would miss: market trend analysis now uses the existing daily-data manager API, and sentiment factors initialize their DB dependency.
- Added `.env.example` because docs and onboarding commands refer to it, and the project had no tracked template file.
- Verification run: `python -m compileall -q main.py src data_provider api bot scripts tests`, targeted `py_compile`, CLI argument probes, `python main.py --help`, `git diff --cached --check`, and `npm run build` in `apps/dsa-web`.
- Local environment note: `flake8` and `pytest` are not installed in the available Python 3.14 runtime, so those commands could not run here.
- Follow-up completion pass: made `src.services` and `data_provider` package exports lazy via module-level `__getattr__`, then verified package import no longer eagerly loads `src.services.task_service` or `data_provider.base` while `from ... import ...` compatibility remains intact.
- Cleaned added Python comments/docstrings that contained Chinese text in the new/modified code paths. Business strings, prompts, report output, and allowed Chinese data values were left untouched.
- Final verification rerun: full `compileall`, targeted `py_compile`, CLI probes for `--golden-cross` and `--news-intel-once`, storage method signature inspection, conflict/static-mapping/missing-method searches, `git diff --check`, and `npm run build`.

## 2026-07-06 FastBull news-driven discovery

- Treated stock analysis as the final review layer, not the discovery entry point. The new flow starts from FastBull Chinese express news and outputs ranked stock candidates.
- Used the FastBull `Lang: zh-cn` header with the `/cn/express-news` referer so the feed returns Chinese titles.
- Implemented the first discovery pass as deterministic rules plus static concept maps and optional realtime quote confirmation. LLM analysis remains optional future enhancement instead of a hard dependency.
- Added `/api/v1/discovery/news`, `python main.py --discover-from-news`, and a Web `/discovery` page for the same pipeline.
- Candidate scoring combines event type, sentiment, recency, direct stock mention, industry/concept mapping, quote movement, volume ratio, turnover, and risk flags.
- Added a per-service prefix resolution cache and skipped common non-A-share FastBull prefixes for the full confirmation path.
- Defaulted realtime market confirmation off for discovery entry points because the news feed should load even when quote providers are slow; users can opt in with `--market-confirm` or the Web toggle. Online company-prefix resolution is also limited to that confirmation path so the default Web page is not blocked by loading a full A-share name table.
- Added retry handling around the FastBull request because the public endpoint can occasionally reset a connection even when a second request succeeds.
- Added a local FastBull JSON cache at `data/news/fastbull_express_news.json`. The FastAPI lifespan starts a 5-second collector that fetches FastBull, deduplicates by news ID, prunes older than 7 days, and writes atomically for later analysis/backtesting.
- Changed discovery to read recent local cache first. If the cache is empty, it seeds one FastBull page into the JSON file so a fresh install still produces data, then later requests read the local cache.
- The Web discovery page also refreshes every 5 seconds from the API, with an in-flight request guard so a slow request does not create overlapping refreshes.
- Split discovery counts into `total_news_count` for the accumulated local 7-day cache and `news_count` for the current scan window. The Web metric now shows both so the 100-row scan limit is not mistaken for cache size.

## 2026-07-06 realtime confirmation default

- Changed news discovery market confirmation to default on in config and the Web discovery page because the user expects the candidate detail fields to show realtime quote data by default.
- Replaced the discovery entry-point dependency on `DataFetcherManager.get_all_realtime_quotes()` with per-candidate `get_realtime_quote(code)` enrichment after candidate generation. This keeps FastBull news analysis usable when AkShare/Eastmoney full-market endpoints reset connections.
- Added a discovery-only Tencent batch quote fast path before the normal per-code fallback. This avoids the Tushare-first global priority from making the 5-second Web refresh wait several seconds per candidate.
- The realtime enrichment window is wider than the requested display count because quote adjustments can change final ranking; slow per-code fallback is still limited to the requested display count.
- Kept `--no-market-confirm` and the Web checkbox as the escape hatch for slow or unavailable realtime quote providers.

## 2026-07-08 full-cache discovery scoring

- Separated FastBull collection page size from discovery scoring scope. `NEWS_DISCOVERY_FASTBULL_PAGE_SIZE=100` controls each upstream FastBull fetch, while `NEWS_DISCOVERY_DEFAULT_LIMIT=0` means scoring reads the full local 7-day cache.
- Kept manual scan limiting available through `--news-limit` and the Web scan-count input for temporary speedups or debugging; `0` is the all-cache mode.
- Changed discovery prefix resolution to use exact/code-only name matching instead of the full pinyin/fuzzy resolver. The full resolver remains available elsewhere, but exact matching keeps 7-day cache scoring responsive.
- Changed candidate `score` from cumulative raw heat to a normalized 0-100 display score using a saturating curve. The original cumulative value is returned as `raw_score` for debugging and score explanation.
- Added a Web display guard that clamps the visible candidate score to 0-100 and shows the cumulative `raw_score` separately as raw heat, so the ranked pool no longer mixes display score and accumulated heat.
- Added deterministic `trade_plan` output for news discovery candidates. The plan includes entry zone, trigger price, stop-loss, take-profit, position percentage, and `rule_id`, so later backtests can replay the same buy-point logic instead of relying on vague labels.
- Chose a conservative first trade-plan rule set: high-risk/bearish candidates become cash signals, missing quote data returns `wait_market_data`, large intraday spikes require pullback entries, and quote-confirmed strength uses breakout triggers.
- Changed Web discovery auto-refresh to preserve the currently selected stock when it still exists in the refreshed candidate list. The view only falls back to the first ranked candidate when the prior stock disappears.
- Split trade-plan display into immediate `decision_label` (`买` / `等` / `不买`) and strategy `entry_label` (`突破买` / `区间买` / `等回踩`). The ranked pool now shows the immediate decision first so users do not need to infer whether a conditional buy point is actionable.

## 2026-07-08 discovery quote parser review

- Reviewed the news discovery module as a research/candidate-pool system rather than an unattended trading system.
- Found that the Tencent realtime quote parser used the low-price field as `high` and the last-trade bundle as `low`, which made many candidates look like immediate breakout buys.
- Fixed the Tencent field mapping in both the discovery batch parser and the normal AkShare realtime fallback parser: field 33 is intraday high, field 34 is intraday low, and field 35 is the last-trade bundle.
- Added parser coverage for both code paths. Full `pytest` could not run in this Python environment because `pytest` is not installed, so targeted direct parser validation was used after `compileall`.
- After the fix, a direct discovery run on the local 7-day cache reported zero `high < low` candidates and produced a healthier mix of `买` / `等` / `不买` decisions instead of making most quote-confirmed candidates look like breakout buys.

## 2026-07-08 discovery signal hardening and snapshots

- Split stock-news mapping quality into explicit sources: `direct_stock`, `direct_prefix`, `industry`, and `concept`. Direct mentions keep the highest confidence, while concept-chain matches get lower confidence and repeated concept/industry matches have reduced marginal score contribution.
- Tightened the immediate `买` label. Price inside the entry zone is no longer sufficient; the candidate must also pass score, risk/reward, volume/turnover, non-limit-up, market trend, sector strength, and technical position checks. Concept-chain candidates are especially strict and fall back to `等` unless all filters are available and pass.
- Added cached technical context for top candidates using MA5/MA10/MA20, ATR14, 20-day prior high, trend score, and price-position score. Added cached market index and sector-ranking context to avoid making the 5-second Web refresh pull all market data every tick.
- Added `DiscoverySignalSnapshotStore`, a JSONL snapshot store at `data/news/discovery_signal_snapshots.jsonl`. Each returned candidate snapshot stores `generated_at`, stock code/name, score, mapping source/confidence, trigger news IDs, quote snapshot, technical/market filters, `rule_id`, entry zone, stop-loss, take-profit, and decision fields.
- Added `DiscoveryBacktestService` plus `GET /api/v1/discovery/backtest` and `python main.py --discover-backtest`. This backtest reads discovery snapshots directly and groups metrics by `rule_id`, including win rate, average return, max drawdown, take-profit hit rate, and stop-loss hit rate.
- Kept discovery backtests separate from the existing `analysis_history` backtest because discovery signals are rule/snapshot based and should not be inferred from LLM report text.

## 2026-07-08 discovery data foundation and architecture

- Replaced the discovery snapshot write path with a SQLite-backed store built on the repo's existing `DatabaseManager` and ORM base. The old JSONL path is still accepted as a legacy import source so previously collected signals can be migrated into the database without a one-off script.
- Versioned every stored discovery signal with `signal_version`, `rule_id`, `generated_at`, `news_ids`, and a `features` snapshot. This keeps future rule tuning/backtests tied to the exact signal payload that was emitted at the time.
- Added a daily aggregated data-quality audit table for discovery pipelines. The first pass records missing FastBull fields, realtime quote gaps/failures, abnormal high/low relationships, zero-amount daily bars, ST counts, rough limit-up/limit-down counts, and provider/source mix.
- Added `/api/v1/discovery/data-quality` so the audit layer is queryable from the product instead of staying hidden in logs.
- Added `/api/v1/discovery/dashboard` as the first research-metrics aggregation layer. It computes today's signal count, buy/wait/avoid distribution, rule-level 30-day backtest summaries, event-type effectiveness, and mapping-source false-positive tendency from stored signals plus backtest outcomes.
- Architecture direction from this point:
  - ingestion layer: FastBull cache + market/daily fetchers + data-quality audits
  - signal layer: deterministic news mapping/classification + versioned signal snapshots
  - simulation layer: discovery-specific backtest engine with increasingly realistic execution rules
  - research layer: dashboard/statistics endpoints and later UI panels for rule tuning
- Tradeoff: the current dashboard is backend-first. I kept the aggregation logic behind service classes and API schemas first, because stable metric definitions matter more than rushing a UI that would later need to be re-labeled or re-queried.

## 2026-07-08 discovery backtest execution realism

- Upgraded the discovery backtest engine from snapshot replay to an assumption-driven simulation layer. The engine now exposes a stable execution contract instead of hiding these choices in ad hoc math.
- Defaulted the engine to A-share style `T+1` entry plus `min_hold_days=1`. This keeps discovery research closer to how a personal discretionary execution flow can actually behave.
- Added three fill modes: `trigger`, `close`, and `next_open`. `trigger` stays the default because the discovery system already emits concrete entry zones / breakout prices and should be able to test them directly.
- Added slippage, commission, and stamp-tax handling directly inside the discovery backtest engine. I returned both gross return and net return (`simulated_return_pct`) plus `cost_drag_pct` so future dashboards can separate rule quality from execution friction.
- Same-stock same-day signals are now deduplicated by default before backtesting. The tie-break keeps the strongest daily signal (buy priority, actionable flag, score, raw score, latest timestamp) because the 5-second discovery refresh would otherwise inflate the apparent opportunity count.
- Signal expiry now comes from the stored `trade_plan.valid_for_days` by default, with an override knob in config / CLI / API when you want research experiments on wider or narrower validity windows.

## 2026-07-08 discovery portfolio and microstructure realism

- Added the next simulation layer above single-signal replay: a portfolio overlay that filters completed trades by concurrent-position cap, same-day new-entry cap, single-position cap, sector cap, and consecutive-loss size reduction.
- Kept the overlay attached to the discovery backtest service instead of pushing it into `discovery.py`. That keeps signal generation deterministic and lets the same stored signal be replayed under multiple portfolio policies later.
- Added A-share microstructure guards directly into execution simulation:
  - locked limit-up days block buys
  - locked limit-down days can delay stop-loss and window-end exits
- Chose to expose both raw signal status and portfolio acceptance fields on each backtest item. This is an important design choice: signal quality and portfolio admissibility are related but not the same thing.
- Added `portfolio_summary` to the backtest/dashboard payload so later UI work can show accepted-vs-rejected trades without recomputing policy logic in the frontend.

## 2026-07-08 discovery research UI and boundary pass

- Finished the `DiscoveryPage` split into two user-facing work modes instead of one mixed surface:
  - candidate workspace = 5-second operator view for the current ranked pool
  - research workspace = slower diagnostic view for dashboard, backtest, and data-quality metrics
- Kept research calculations backend-owned. The frontend only renders `/api/v1/discovery/dashboard`, `/api/v1/discovery/backtest`, and `/api/v1/discovery/data-quality` responses and does not recompute rule metrics or portfolio policy locally.
- Preserved the selected candidate code across candidate refreshes so the 5-second polling loop does not reset the user's inspection context on every update.
- Chose not to force a large backend split of `src/news_intel/discovery.py` in the same pass even though it is now large. The rule set is still actively changing, so the safer move right now is to stabilize the public boundaries (`snapshot_store`, `backtest`, `dashboard`, typed API payloads) and document the next extraction plan before slicing internals.
- Current high-value extraction targets for the next architecture pass:
  - `src/news_intel/discovery.py` -> `mapping.py`, `quote_enrichment.py`, `technical_context.py`, `trade_plan.py`
  - `src/news_intel/discovery_backtest.py` -> `execution.py`, `portfolio_overlay.py`
  - `apps/dsa-web/src/pages/DiscoveryPage.tsx` -> `pages/discovery/CandidateWorkspace.tsx`, `ResearchWorkspace.tsx`, `CandidateDetail.tsx`
- Verification for this pass:
  - `python -m compileall -q main.py api src data_provider tests`
  - `npm run build` in `apps/dsa-web`
  - direct invocation of the 12 `test_discovery_*` regression tests in `tests/test_news_discovery.py` because `pytest` is unavailable in the local Python runtime

## 2026-07-08 discovery research performance stabilization

- The first research-page rewrite exposed an architecture problem: the Web page was calling both `/api/v1/discovery/dashboard` and `/api/v1/discovery/backtest`, while the dashboard service itself already ran a backtest internally. That duplicated the heaviest workload.
- I kept the detailed backtest endpoint for CLI/API experiments, but changed the dashboard contract to include a `backtest_overview` block (engine version, assumptions, status counts, evaluated/completed/accepted counts). The Web research page now uses that summary instead of triggering a second full replay.
- The research workspace refresh cadence is now 120 seconds instead of 30 seconds. The candidate workspace remains 5 seconds because it is an operator-facing live surface; the research workspace is diagnostic and should avoid hammering heavier replay endpoints.
- Discovery backtests now prefetch reusable daily bars once per stock code per run instead of fetching forward bars independently for every stored signal snapshot. In the current local dataset this cuts the repeated daily-bar fetch pattern from thousands of requests down to one fetch window per code.
- Discovery backtests now short-circuit signals whose full forward replay window has not elapsed yet. This is a deliberate research choice: for the interactive dashboard, a "pending forward window" status is more honest and much cheaper than pretending today's signals can already be fully backtested.
- Found and fixed a separate durability bug while validating the dashboard: repeated legacy JSONL imports into SQLite could fail on the `signal_key` unique constraint. The import path is now idempotent with SQLite `OR IGNORE`, so restarts and repeated reads do not poison the store.
- Fresh API timing after the stabilization pass on the local machine:
  - `/api/v1/discovery/data-quality?days=30` responded in about `0.4s`
  - `/api/v1/discovery/dashboard?days=30&limit=5000&horizon_days=5` responded in about `7.9s`

## 2026-07-08 signal invalidation exit ordering fix

- Root cause: `_simulate_exit()` only checked `signal_invalidation_price` after an early `continue` that skipped bars without stop-loss or take-profit hits. That meant a clean close-below-invalidaton bar could fall through to the time-stop exit.
- Fix: keep stop-loss and take-profit ahead of close-based invalidation, but let invalidation run even when neither intraday trigger fires.
- Tradeoff: when take-profit and invalidation both happen on the same daily bar, the engine still prefers the intraday take-profit path. That keeps the simulation conservative and consistent with the existing stop-loss-first ambiguity handling.
