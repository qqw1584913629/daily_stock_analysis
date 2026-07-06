# 新闻情报模块配置说明

## 环境变量配置

在 `.env` 文件中添加以下配置项：

```bash
# ==================== News Intelligence Module ====================

# 启用新闻情报模块
NEWS_INTEL_ENABLED=true

# 轮询间隔（秒），默认 5 分钟
NEWS_INTEL_POLL_INTERVAL=300

# 批量处理大小
NEWS_INTEL_BATCH_SIZE=20

# 信号保存阈值（0-1）
NEWS_INTEL_CONFIDENCE_THRESHOLD=0.7

# 推送通知阈值（0-1）
NEWS_INTEL_NOTIFY_THRESHOLD=0.8

# Level 2 过滤阈值（0-1）
NEWS_INTEL_LEVEL2_THRESHOLD=0.6

# 每日 LLM 调用上限
NEWS_INTEL_MAX_LLM_CALLS_PER_DAY=200

# 数据源配置
NEWS_INTEL_USE_AKSHARE=true           # 使用 AkShare 采集东财快讯
NEWS_INTEL_USE_SEARCH=false           # 使用 SearchService 搜索
NEWS_INTEL_SEARCH_QUERIES=A股政策,证监会公告,行业政策

# LLM 模型配置
NEWS_INTEL_FILTER_MODEL=gemini/gemini-1.5-flash    # 初筛模型（便宜）
NEWS_INTEL_ANALYSIS_MODEL=gpt-4o-mini              # 深度分析模型

# 去重配置
NEWS_INTEL_DEDUP_WINDOW_HOURS=24      # 去重时间窗口（小时）
```

## 使用方式

### 1. 持续运行模式

```bash
python main.py --news-intel
```

持续监控新闻，每 5 分钟（可配置）采集一次，自动分析并推送高置信度信号。

### 2. 单次运行模式

```bash
python main.py --news-intel-once
```

执行一次新闻采集和分析，适合测试或定时任务。

### 3. 历史回填模式

```bash
python main.py --news-intel-backfill 24
```

回填最近 24 小时的历史新闻并分析。

## 数据库表

新闻情报模块会自动创建 `news_signals` 表，存储分析生成的交易信号。

## 量化模块集成

新闻情报模块会自动为量化选股提供实时情绪评分，替换原来的固定值 50。

运行量化选股时，情绪因子会自动使用新闻情报数据：

```bash
python main.py --multi-factor
```

## 成本控制

- 三级过滤机制：关键词过滤 → 规则评分 → LLM 批量初筛
- 每日 LLM 调用上限：默认 200 次/天
- 使用便宜模型做初筛：Gemini Flash
- 知识库快速匹配：减少 LLM 依赖

## 通知推送

高置信度信号（confidence >= 0.8）会自动推送到已配置的通知渠道：

- 企业微信
- 飞书
- Telegram
- 钉钉
- 邮件
- Discord

## 注意事项

1. 需要安装 `akshare` 依赖：`pip install akshare`
2. 建议配置至少一个 LLM API Key（Gemini/OpenAI/Claude/DeepSeek）
3. 首次运行会自动创建数据库表
4. 持续运行模式使用 Ctrl+C 优雅退出
