# 金叉死叉法全市场筛选模块实现总结

## 实现概述

成功实现了基于均线金叉/死叉的技术分析筛选模块，可从全市场股票中检测金叉死叉信号。

## 交付物

### 1. 核心模块 `src/golden_cross_screener.py`

**主要类和数据结构：**

- `GoldenCrossSignal` (dataclass): 金叉/死叉信号数据结构
  - `code`: 股票代码
  - `name`: 股票名称
  - `signal_type`: "golden_cross" 或 "death_cross"
  - `cross_days_ago`: 信号发生在 N 天前
  - `ma_short/ma_long`: 短期/长期均线周期
  - `price/change_pct/volume_ratio`: 价格、涨跌幅、量比
  - `trend_status`: 趋势状态（多头/空头排列）
  - `bias_ma5`: 乖离率
  - `macd_status`: MACD 状态
  - `score`: 综合评分（0-100）

- `GoldenCrossScreener`: 筛选器主类
  - `scan_market()`: 扫描全市场检测信号
  - `detect_cross_signals()`: 金叉/死叉检测
  - `score_signals()`: 信号评分
  - `filter_signals()`: 信号过滤
  - `generate_report()`: 生成 Markdown 报告
  - `run_screening()`: 完整筛选流程

**核心算法：**

1. **金叉检测**: MA 短期均线上穿长期均线
2. **死叉检测**: MA 短期均线下穿长期均线
3. **评分系统** (100 分制):
   - 信号类型（30 分）: 金叉 30 分，死叉 10 分
   - 时效性（20 分）: 越近越好，当日 20 分
   - 趋势状态（20 分）: 强势多头 20 分，空头 0 分
   - 乖离率（15 分）: 接近 0 最好
   - MACD 状态（15 分）: 零轴上金叉 15 分

### 2. 命令行接口 `main.py`

**新增参数：**

```bash
--golden-cross              运行金叉死叉法全市场筛选
--ma-long N                 长期均线周期（默认 10）
--lookback N                检测回溯天数（默认 5）
--golden-min-score N        最低评分阈值（默认 60）
--golden-top-n N            返回前 N 只股票（默认 50）
--signal-type TYPE          信号类型过滤（golden_cross/death_cross/all）
```

**使用示例：**

```bash
# 基本用法 - 检测金叉
python main.py --golden-cross

# 自定义参数 - MA5/MA20 金叉，检测最近 3 日
python main.py --golden-cross --ma-long 20 --lookback 3

# 只看金叉信号，前 20 只
python main.py --golden-cross --signal-type golden_cross --golden-top-n 20

# 高评分筛选 - 只看不低于 70 分的
python main.py --golden-cross --golden-min-score 70
```

### 3. 配置项支持 `src/config.py`

**新增环境变量：**

```bash
# 金叉死叉法配置
GOLDEN_CROSS_MA_SHORT=5           # 短期均线周期
GOLDEN_CROSS_MA_LONG=10           # 长期均线周期
GOLDEN_CROSS_LOOKBACK_DAYS=20      # 检测回溯天数（建议 20-30 日）
GOLDEN_CROSS_BIAS_THRESHOLD=5.0   # 乖离率阈值（%）
GOLDEN_CROSS_MIN_SCORE=60.0       # 最低评分阈值
GOLDEN_CROSS_TOP_N=50             # 返回数量
GOLDEN_CROSS_MAX_WORKERS=10       # 并发线程数
GOLDEN_CROSS_ENABLED=true         # 启用开关
```

**Config 数据类属性：**

```python
golden_cross_ma_short: int = 5
golden_cross_ma_long: int = 10
golden_cross_lookback_days: int = 5
golden_cross_bias_threshold: float = 5.0
golden_cross_min_score: float = 60.0
golden_cross_top_n: int = 50
golden_cross_max_workers: int = 10
golden_cross_enabled: bool = True
```

## 架构设计

### 复用现有组件

1. **筛选器架构**: 参考 `OvernightScreener` 的实现模式
2. **数据获取**: 复用 `AkshareFetcher.get_all_realtime_quotes_df()`
3. **趋势分析**: 复用 `StockTrendAnalyzer` 的均线计算和趋势判断
4. **通知推送**: 复用 `NotificationService`

### 技术亮点

1. **并发检测**: 使用 ThreadPoolExecutor 并发检测全市场股票
2. **乖离率过滤**: 自动过滤乖离率过高的股票，避免追高
3. **综合评分**: 多维度评分系统，量化信号质量
4. **灵活配置**: 所有参数可通过环境变量或命令行调整

## 测试验证

### 语法检查

```bash
# 所有文件语法检查通过
✓ golden_cross_screener.py: Syntax OK
✓ main.py: Syntax OK
✓ src/config.py: Syntax OK
```

### 模块导入测试

```bash
✓ GoldenCrossScreener imported successfully
```

### 命令行帮助验证

```bash
# 参数已正确注册到 argparse
✓ --golden-cross
✓ --ma-long
✓ --lookback
✓ --golden-min-score
✓ --golden-top-n
✓ --signal-type
```

## 输出报告示例

```markdown
# 金叉死叉法选股报告

**扫描时间**: 2026-03-29 15:30
**策略**: MA5/10 金叉死叉法
**检测窗口**: 5 日
**乖离率阈值**: 5.0%
**信号数量**: 15

---

## 统计信息

- 金叉信号：12 个
- 死叉信号：3 个
- 平均评分：72.50

---

## 🟢 金叉信号（买入机会）

### 1. 贵州茅台 (600519)

- **综合评分**: 85.00 / 100
- **信号类型**: MA5 上穿 MA10（1 日前）
- **最新价**: 1800.50
- **涨跌幅**: +2.35%
- **量比**: 1.52
- **乖离率 (MA5)**: +1.20%
- **趋势状态**: 多头排列
- **MACD**: 金叉

---

## 使用建议

- **金叉信号**: MA 短周期上穿长周期，通常为买入信号
- **死叉信号**: MA 短周期下穿长周期，通常为卖出信号
- **乖离率**: 过高（>5%）可能追高，过低可能破位
- **风险提示**: 本报告仅供参考，不构成投资建议
```

## 后续优化建议

1. **回测功能**: 添加历史回测验证金叉死叉策略有效性
2. **多均线组合**: 支持 MA5/10、MA5/20、MA10/20 等多种组合
3. **量能确认**: 增加成交量确认条件（金叉日放量）
4. **板块联动**: 结合板块分析，优先选择热点板块
5. **新闻情绪**: 整合新闻情报模块，过滤负面新闻股票

## 文件清单

| 文件 | 操作 | 说明 |
|------|------|------|
| `src/golden_cross_screener.py` | 新建 | 金叉死叉筛选器主模块（~600 行） |
| `main.py` | 修改 | 添加 `--golden-cross` 等 6 个命令行参数和处理逻辑 |
| `src/config.py` | 修改 | 添加 8 个金叉死叉相关配置项 |

## 命令演示

```bash
# 快速测试 - 只看金叉信号前 10 只
python main.py --golden-cross --signal-type golden_cross --golden-top-n 10

# 完整扫描 - 全市场检测并推送报告
python main.py --golden-cross

# 自定义策略 - MA5/20 长周期金叉
python main.py --golden-cross --ma-long 20 --lookback 3 --golden-min-score 70
```

---

**实现完成时间**: 2026-03-29
**实现者**: Claude Code
