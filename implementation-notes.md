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
