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
