# 全市场股票扫描 - 快速开始

## 一分钟上手

```bash
# 扫描全市场，返回评分>=60分的前50只股票
python main.py --scan-market
```

就这么简单！系统会自动：
1. 扫描全市场5000+只A股
2. 快速筛选出200-500只候选
3. 批量评分并排序
4. 生成报告并推送

---

## 常用命令

```bash
# 基础用法
python main.py --scan-market

# 只要高分股票（评分>=70分）
python main.py --scan-market --min-score 70

# 返回更多股票（前100只）
python main.py --scan-market --top-n 100

# 组合使用
python main.py --scan-market --min-score 65 --top-n 30

# 不推送通知
python main.py --scan-market --no-notify

# 调试模式
python main.py --scan-market --debug
```

---

## 配置筛选条件

编辑 `.env` 文件：

```bash
# 只扫描中小盘股（50-200亿）
MARKET_SCAN_MV_MIN=50
MARKET_SCAN_MV_MAX=200

# 只扫描强势股（涨幅2%-5%）
MARKET_SCAN_GAIN_MIN=2
MARKET_SCAN_GAIN_MAX=5

# 量比要求
MARKET_SCAN_VOLUME_RATIO_MIN=1.2

# 换手率要求
MARKET_SCAN_TURNOVER_MIN=3
MARKET_SCAN_TURNOVER_MAX=15
```

---

## 报告示例

```markdown
# 全市场股票扫描报告

**扫描时间**: 2026-03-10 14:30
**高分股票数量**: 25

## 统计信息

- 平均评分: 67.85
- 强烈买入: 3 只
- 买入: 15 只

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
```

---

## 评分说明

**总分100分**，由6个维度组成：

| 维度 | 权重 | 说明 |
|------|------|------|
| 趋势 | 30分 | 多头排列得分高 |
| 乖离率 | 20分 | 接近MA5得分高 |
| 量能 | 15分 | 缩量回调得分高 |
| 支撑 | 10分 | 获得均线支撑得分高 |
| MACD | 15分 | 金叉和多头得分高 |
| RSI | 10分 | 超卖和强势得分高 |

**买入信号**：
- 🔥🔥🔥 强烈买入：评分>=75分，多头排列
- 🔥🔥 买入：评分>=60分，趋势向好
- 🔥 持有：评分>=45分
- ⚠️ 观望：评分>=30分
- ❌ 卖出：评分<30分

---

## 性能

- **全市场股票数**：~5000只
- **筛选后候选数**：200-500只
- **总耗时**：~35秒
- **并发线程数**：10（可配置）

---

## 详细文档

- [完整使用指南](./docs/MARKET_SCAN_GUIDE.md)
- [实现总结](./MARKET_SCAN_IMPLEMENTATION.md)
- [配置说明](./README.md#配置说明)

---

## 常见问题

**Q: 为什么没有找到高分股票？**

A: 可能原因：
1. 评分阈值太高（降低 `--min-score`）
2. Phase 1筛选条件太严格（放宽 `.env` 中的条件）
3. 当前市场整体偏弱

**Q: 如何提高扫描速度？**

A:
1. 增加并发线程数：`MARKET_SCAN_MAX_WORKERS=20`
2. 设置合理的Phase 1筛选条件
3. 使用缓存（默认已启用）

**Q: 可以定时运行吗？**

A: 可以，使用系统定时任务：
```bash
# Linux/Mac (crontab)
30 14 * * 1-5 cd /path/to/project && python main.py --scan-market

# Windows (Task Scheduler)
# 创建任务，每天14:30运行
```

---

## 风险提示

本模块仅供参考，不构成投资建议。投资有风险，入市需谨慎。
