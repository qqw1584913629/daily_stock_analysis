# 全市场股票扫描和评分模块使用指南

## 功能概述

全市场股票扫描和评分模块能够**自动扫描全市场股票，找出评分高的股票**，无需手动指定股票代码。

### 核心特性

- ✅ **全市场扫描**：自动扫描5000+只A股
- ✅ **智能评分**：基于技术指标的量化评分（0-100分）
- ✅ **快速筛选**：两阶段筛选，30秒内完成
- ✅ **可配置**：支持自定义筛选条件和评分权重
- ✅ **自动推送**：生成报告并推送通知

---

## 快速开始

### 1. 基础用法

```bash
# 扫描全市场，返回评分>=60分的前50只
python main.py --scan-market
```

### 2. 自定义评分阈值

```bash
# 只返回评分>=70分的股票
python main.py --scan-market --min-score 70
```

### 3. 自定义返回数量

```bash
# 返回前100只高分股票
python main.py --scan-market --top-n 100
```

### 4. 组合使用

```bash
# 评分>=65分，返回前30只，不推送通知
python main.py --scan-market --min-score 65 --top-n 30 --no-notify
```

---

## 工作流程

### Phase 1: 快速筛选（基于实时行情）

从全市场5000只股票中快速筛选出200-500只候选股票。

**筛选条件**（可在 `.env` 中配置）：
- 排除ST股票
- 排除停牌股票
- 排除涨停/跌停股票
- 可选：涨幅范围、量比、换手率、市值筛选

**耗时**：~2秒

### Phase 2: 批量评分（基于技术指标）

对候选股票进行并发评分，使用 `StockTrendAnalyzer` 分析技术指标。

**评分维度**（总分100分）：
- **趋势（30分）**：强势多头30分，多头26分，弱势多头18分
- **乖离率（20分）**：接近MA5得20分，偏离1%扣4分
- **量能（15分）**：缩量回调15分（最佳），放量上涨12分
- **支撑（10分）**：MA5支撑5分，MA10支撑5分
- **MACD（15分）**：零轴上金叉15分，金叉12分，多头8分
- **RSI（10分）**：超卖10分，强势8分，中性5分

**耗时**：~30-60秒（10线程并发）

### Phase 3: 生成报告

按评分排序，筛选高分股票，生成Markdown报告并推送。

**耗时**：<1秒

---

## 配置说明

### 环境变量配置（.env）

```bash
# ===================================
# 全市场扫描配置
# ===================================
MARKET_SCAN_ENABLED=true

# Phase 1 快速筛选条件（留空则不筛选）
MARKET_SCAN_GAIN_MIN=          # 涨幅下限（%），如：-5
MARKET_SCAN_GAIN_MAX=          # 涨幅上限（%），如：5
MARKET_SCAN_VOLUME_RATIO_MIN=  # 量比下限，如：1.0
MARKET_SCAN_TURNOVER_MIN=      # 换手率下限（%），如：2
MARKET_SCAN_TURNOVER_MAX=      # 换手率上限（%），如：20
MARKET_SCAN_MV_MIN=            # 市值下限（亿），如：10
MARKET_SCAN_MV_MAX=            # 市值上限（亿），如：1000

# Phase 2 评分筛选
MARKET_SCAN_MIN_SCORE=60       # 最低评分，默认60分
MARKET_SCAN_TOP_N=50           # 返回前N只，默认50只

# 性能配置
MARKET_SCAN_MAX_WORKERS=10     # 并发线程数，默认10
MARKET_SCAN_CACHE_TTL=600      # 缓存时间（秒），默认10分钟
```

### 配置示例

#### 示例1：保守型（只要高质量股票）

```bash
MARKET_SCAN_GAIN_MIN=-2        # 涨幅不低于-2%
MARKET_SCAN_GAIN_MAX=3         # 涨幅不超过3%
MARKET_SCAN_VOLUME_RATIO_MIN=1.2  # 量比>=1.2
MARKET_SCAN_TURNOVER_MIN=3     # 换手率>=3%
MARKET_SCAN_TURNOVER_MAX=15    # 换手率<=15%
MARKET_SCAN_MV_MIN=50          # 市值>=50亿
MARKET_SCAN_MV_MAX=500         # 市值<=500亿
MARKET_SCAN_MIN_SCORE=70       # 评分>=70分
MARKET_SCAN_TOP_N=20           # 只返回前20只
```

#### 示例2：激进型（更多机会）

```bash
MARKET_SCAN_GAIN_MIN=-5        # 涨幅不低于-5%
MARKET_SCAN_GAIN_MAX=8         # 涨幅不超过8%
MARKET_SCAN_VOLUME_RATIO_MIN=0.8  # 量比>=0.8
MARKET_SCAN_TURNOVER_MIN=2     # 换手率>=2%
MARKET_SCAN_TURNOVER_MAX=25    # 换手率<=25%
MARKET_SCAN_MV_MIN=10          # 市值>=10亿
MARKET_SCAN_MV_MAX=1000        # 市值<=1000亿
MARKET_SCAN_MIN_SCORE=55       # 评分>=55分
MARKET_SCAN_TOP_N=100          # 返回前100只
```

#### 示例3：不使用Phase 1筛选（全市场评分）

```bash
# 留空所有Phase 1筛选条件
MARKET_SCAN_GAIN_MIN=
MARKET_SCAN_GAIN_MAX=
MARKET_SCAN_VOLUME_RATIO_MIN=
MARKET_SCAN_TURNOVER_MIN=
MARKET_SCAN_TURNOVER_MAX=
MARKET_SCAN_MV_MIN=
MARKET_SCAN_MV_MAX=

# 只使用评分筛选
MARKET_SCAN_MIN_SCORE=65
MARKET_SCAN_TOP_N=50
```

---

## 买入信号分级

系统根据综合评分生成买入信号：

| 信号 | 评分范围 | 条件 | 建议 |
|------|---------|------|------|
| 🔥🔥🔥 强烈买入 | ≥75分 | 多头排列 | 重点关注，可重仓 |
| 🔥🔥 买入 | ≥60分 | 趋势向好 | 适当配置 |
| 🔥 持有 | ≥45分 | - | 观察为主 |
| ⚠️ 观望 | ≥30分 | - | 等待更好时机 |
| ❌ 卖出 | <30分 | - | 不建议买入 |

---

## 报告示例

```markdown
# 全市场股票扫描报告

**扫描时间**: 2026-03-10 14:30
**高分股票数量**: 25

---

## 统计信息

- 平均评分: 67.85
- 强烈买入: 3 只
- 买入: 15 只

---

## 高分股票 TOP 20

### 1. 贵州茅台 (600519) 🔥🔥🔥

- **综合评分**: 82.50 / 100
- **买入信号**: 强烈买入
- **趋势状态**: 强势多头
- **最新价**: 1650.00
- **涨跌幅**: 2.35%
- **量比**: 1.45
- **换手率**: 0.85%
- **乖离率(MA5)**: 1.20%
- **MACD**: 零轴上金叉
- **RSI**: 强势买入

### 2. 宁德时代 (300750) 🔥🔥

- **综合评分**: 68.20 / 100
- **买入信号**: 买入
- **趋势状态**: 多头排列
- ...

---

## 使用建议

- **强烈买入（🔥🔥🔥）**: 评分>=75分，多头排列，可重点关注
- **买入（🔥🔥）**: 评分>=60分，趋势向好，可适当配置
- **持有（🔥）**: 评分>=45分，观察为主
- **风险提示**: 本报告仅供参考，不构成投资建议
```

---

## Python 脚本调用

```python
from src.overnight_holding.screener import OvernightScreener
from src.config import get_config

# 创建扫描器
config = get_config()
screener = OvernightScreener(config)

# 扫描和评分
high_score_stocks = screener.scan_and_score_market(
    min_score=60.0,
    top_n=50,
    use_phase1_filter=True
)

# 生成报告
report = screener.generate_market_scan_report(high_score_stocks)
print(report)

# 获取具体股票信息
for stock in high_score_stocks[:10]:
    print(f"{stock['name']}({stock['code']}): {stock['score']:.2f}分")
```

---

## 性能优化

### 1. 缓存机制

- 实时行情缓存：10分钟
- K线数据缓存：1小时

### 2. 并发处理

- 默认10线程并发
- 可通过 `MARKET_SCAN_MAX_WORKERS` 调整

### 3. 分批处理

- 自动分批评分，避免内存溢出
- 每批100只股票

### 4. 预期性能

| 阶段 | 处理数量 | 耗时 |
|------|---------|------|
| Phase 1 快速筛选 | 5000只 → 200只 | ~2秒 |
| Phase 2 批量评分 | 200只 → 评分排序 | ~30秒 |
| Phase 3 生成报告 | TOP 50 | <1秒 |
| **总耗时** | **5000只 → TOP 50** | **~35秒** |

---

## 常见问题

### Q1: 为什么扫描速度慢？

**A**: 可能原因：
1. 网络延迟：数据获取依赖网络
2. 候选股票过多：Phase 1筛选条件太宽松
3. 并发线程数太少：增加 `MARKET_SCAN_MAX_WORKERS`

**解决方案**：
- 设置合理的Phase 1筛选条件
- 增加并发线程数（如20）
- 使用缓存（默认已启用）

### Q2: 如何只扫描特定板块？

**A**: 通过市值和涨幅筛选：
```bash
# 只扫描中小盘股（50-200亿）
MARKET_SCAN_MV_MIN=50
MARKET_SCAN_MV_MAX=200

# 只扫描强势股（涨幅2%-5%）
MARKET_SCAN_GAIN_MIN=2
MARKET_SCAN_GAIN_MAX=5
```

### Q3: 评分标准可以自定义吗？

**A**: 评分标准在 `src/stock_analyzer.py` 的 `_generate_signal()` 方法中定义。可以修改权重：
- 趋势：30分
- 乖离率：20分
- 量能：15分
- 支撑：10分
- MACD：15分
- RSI：10分

### Q4: 如何定时运行扫描？

**A**: 使用系统定时任务（cron/Task Scheduler）：
```bash
# Linux/Mac (crontab)
30 14 * * 1-5 cd /path/to/project && python main.py --scan-market

# Windows (Task Scheduler)
# 创建任务，每天14:30运行
```

---

## 注意事项

1. **数据源依赖**：依赖 efinance 获取实时行情，需要网络连接
2. **交易时间**：建议在交易时间运行，数据更准确
3. **风险提示**：本模块仅供参考，不构成投资建议
4. **资源消耗**：全市场扫描会消耗较多CPU和网络资源

---

## 更新日志

### v1.0.0 (2026-03-10)

- ✅ 实现全市场股票扫描
- ✅ 实现批量评分系统
- ✅ 支持两阶段筛选
- ✅ 支持自定义配置
- ✅ 生成Markdown报告
- ✅ 支持推送通知

---

## 相关文档

- [一夜持股法使用指南](./OVERNIGHT_HOLDING_GUIDE.md)
- [趋势分析系统说明](./TREND_ANALYSIS.md)
- [配置文件说明](../README.md#配置说明)
