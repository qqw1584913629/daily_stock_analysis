# 新闻情报模块 - 快速开始

## 5 分钟快速上手

### 步骤 1: 安装依赖

```bash
pip install akshare
```

### 步骤 2: 配置环境变量

在 `.env` 文件中添加（最小配置）：

```bash
# 启用新闻情报模块
NEWS_INTEL_ENABLED=true

# LLM 配置（至少配置一个）
GEMINI_API_KEY=your_gemini_api_key
# 或
OPENAI_API_KEY=your_openai_api_key
```

### 步骤 3: 运行数据库迁移

```bash
python scripts/migrate_news_signals.py
```

### 步骤 4: 测试运行

```bash
# 单次运行测试
python main.py --news-intel-once --no-notify
```

## 完整配置（可选）

在 `.env` 文件中添加更多配置：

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
NEWS_INTEL_USE_AKSHARE=true
NEWS_INTEL_USE_SEARCH=false

# LLM 模型配置
NEWS_INTEL_FILTER_MODEL=gemini/gemini-1.5-flash
NEWS_INTEL_ANALYSIS_MODEL=gpt-4o-mini

# 去重时间窗口（小时）
NEWS_INTEL_DEDUP_WINDOW_HOURS=24
```

## 使用场景

### 场景 1: 单次分析（测试/定时任务）

```bash
python main.py --news-intel-once
```

适合：
- 测试功能
- 定时任务（cron/GitHub Actions）
- 手动触发分析

### 场景 2: 持续监控（7x24 运行）

```bash
python main.py --news-intel
```

适合：
- 服务器部署
- 实时监控
- 自动推送通知

按 `Ctrl+C` 优雅退出。

### 场景 3: 历史回填

```bash
# 回填最近 24 小时的新闻
python main.py --news-intel-backfill 24

# 回填最近 7 天的新闻
python main.py --news-intel-backfill 168
```

适合：
- 首次启动
- 补充历史数据
- 回测验证

### 场景 4: 量化选股（自动使用情绪评分）

```bash
python main.py --multi-factor
```

量化选股会自动使用新闻情报模块提供的实时情绪评分。

## 验证安装

运行测试脚本：

```bash
python tests/test_news_intel_module.py
```

预期输出：
```
✓ NewsItem created
✓ NewsSignal created
✓ Matched industries: ['新能源汽车']
✓ Related stocks: ['比亚迪', '宁德时代', '赣锋锂业']
✓ All tests passed!
```

## 查看结果

### 1. 数据库查询

```python
from src.storage import get_db
from datetime import datetime, timedelta

db = get_db()

# 查询最近 24 小时的信号
cutoff_time = datetime.now() - timedelta(hours=24)
signals = db.get_news_signals_by_stock("600519", cutoff_time)

for signal in signals:
    print(f"{signal.title}: {signal.sentiment} ({signal.confidence:.0%})")
```

### 2. 情绪评分查询

```python
from src.news_intel.sentiment_provider import SentimentProvider
from src.storage import get_db

provider = SentimentProvider(get_db())

# 获取股票情绪评分
score = provider.get_sentiment_score("600519", lookback_hours=24)
print(f"600519 情绪评分: {score:.1f}")

# 获取详细摘要
summary = provider.get_signal_summary("600519", lookback_hours=24)
print(f"信号数量: {summary['total_signals']}")
print(f"利好: {summary['bullish_count']}, 利空: {summary['bearish_count']}")
```

## 通知推送

配置通知渠道（任选其一或多个）：

```bash
# 企业微信
WECHAT_WEBHOOK_URL=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxx

# 飞书
FEISHU_WEBHOOK_URL=https://open.feishu.cn/open-apis/bot/v2/hook/xxx

# Telegram
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id

# 邮件
EMAIL_SENDER=your_email@gmail.com
EMAIL_PASSWORD=your_password
EMAIL_RECEIVERS=receiver1@example.com,receiver2@example.com
```

高置信度信号（confidence >= 0.8）会自动推送。

## 成本估算

### 默认配置（每日 200 次 LLM 调用上限）

假设每天采集 2000 条新闻：
- Level 1 过滤掉 1800 条（90%）
- Level 2 过滤掉 100 条（5%）
- Level 3 批量初筛 100 条（约 10 次调用）
- 深度分析 50 条（约 50 次调用）

**总计：约 60 次/天**

### 成本（以 Gemini 为例）

- Gemini Flash: $0.075/1M tokens
- 假设每次调用 1000 tokens
- 60 次/天 × 1000 tokens × $0.075/1M = **$0.0045/天**
- **月成本：约 $0.14**

## 故障排查

### 问题 1: AkShare 返回空数据

**原因**：非交易时间或网络问题

**解决**：
- 在交易时间测试
- 检查网络连接
- 启用 SearchService 作为备用数据源

### 问题 2: LLM 调用失败

**原因**：API Key 未配置或无效

**解决**：
- 检查 `.env` 文件中的 API Key
- 验证 API Key 有效性
- 配置多个 LLM 作为 fallback

### 问题 3: 数据库错误

**原因**：未运行迁移脚本

**解决**：
```bash
python scripts/migrate_news_signals.py
```

### 问题 4: 情绪评分始终为 50

**原因**：没有历史信号数据

**解决**：
```bash
# 先运行一次新闻情报分析
python main.py --news-intel-once

# 或回填历史数据
python main.py --news-intel-backfill 24
```

## 下一步

- 查看完整文档：`docs/NEWS_INTEL_CONFIG.md`
- 查看实施总结：`docs/NEWS_INTEL_PHASE1_SUMMARY.md`
- 运行测试：`python tests/test_news_intel_module.py`
- 查看计划：原始实施计划文档

## 技术支持

遇到问题？
1. 查看日志：`logs/stock_analysis_YYYYMMDD.log`
2. 运行测试：`python tests/test_news_intel_module.py`
3. 检查配置：`python -c "from src.config import get_config; print(get_config().news_intel_enabled)"`
