# 快速使用指南

## 基础命令

```bash
# 运行一夜持股法（默认策略）
python main.py --overnight

# 扫描全市场股票并评分
python main.py --scan-market

# 自定义评分阈值和数量
python main.py --scan-market --min-score 70 --top-n 30
```

## 配置说明

所有配置项在 `.env` 文件中：

```bash
# 新闻分析
OVERNIGHT_NEWS_ENABLED=true

# 风险控制
OVERNIGHT_RISK_FILTER_ENABLED=true
OVERNIGHT_TIME_WINDOW=14:30-15:00

# 资金流向
OVERNIGHT_FUND_FLOW_ENABLED=true

# 板块联动
OVERNIGHT_SECTOR_ENABLED=true

# 评分权重（四维度）
OVERNIGHT_SCORE_WEIGHTS=tech:50,news:30,fund:10,sector:10
```

## 功能说明

### 四维度评分
- **技术分析 50%**: 趋势、均线、MACD、RSI
- **新闻情绪 30%**: LLM分析新闻情绪
- **资金流向 10%**: 主力资金净流入
- **板块联动 10%**: 板块排名 + 相对强度

### 风险控制
- ST股票过滤（一票否决）
- 连续涨停检查（默认≥2天过滤）
- 高位风险（乖离率>10%过滤）
- 量比异常（>10倍中风险）
- 时间窗口（14:30-15:00）

## 策略配置

### 内置策略

1. **overnight_holding** - 一夜持股法
   - 涨幅: 3-5%
   - 持仓: 1天
   - 适合: 短线交易

2. **trend_breakout** - 趋势突破
   - 涨幅: -2% 到 8%
   - 持仓: 5天
   - 适合: 中短线

3. **value_pullback** - 价值回踩
   - 涨幅: -5% 到 2%
   - 持仓: 10天
   - 适合: 中长线

### 自定义策略

在 `strategies/screening/` 创建 YAML 文件：

```yaml
name: my_strategy
display_name: 我的策略
strategy_type: screening

filters:
  change_pct: {min: 2.0, max: 6.0}
  volume_ratio: {min: 1.5}
  turnover_rate: {min: 4.0, max: 12.0}
  market_cap: {min: 40, max: 250}

scoring:
  technical: 0.55
  news: 0.25
  fund_flow: 0.12
  sector: 0.08

holding_period: 3
```

## 常见问题

**Q: 如何禁用某个维度？**
```bash
# 在 .env 中设置
OVERNIGHT_NEWS_ENABLED=false
# 或将权重设为0
OVERNIGHT_SCORE_WEIGHTS=tech:70,news:0,fund:15,sector:15
```

**Q: 新闻分析需要什么？**
- 搜索引擎 API Key（Tavily/SerpAPI/Bocha）
- LLM 配置（Gemini/OpenAI/Claude等）

**Q: 如何调整时间窗口？**
```bash
# 在 .env 中修改
OVERNIGHT_TIME_WINDOW=09:30-15:00
```

**Q: 如何查看详细日志？**
```bash
python main.py --overnight --debug
```

## 性能说明

- 50只候选股票完整分析: 4-6分钟
- 仅技术分析: 30-60秒
- 缓存有效期: 新闻1小时，资金/板块会话级

## 详细文档

- `IMPLEMENTATION_REPORT.md` - 完整实施报告
- `PHASE1_REPORT.md` - 第一阶段详细说明
- `PHASE2_REPORT.md` - 第二阶段详细说明
- `PHASE3_REPORT.md` - 第三阶段详细说明

## 测试验证

```bash
# 运行测试
python test_phase1.py  # 第一阶段测试
python test_phase2.py  # 第二阶段测试
python test_phase3.py  # 第三阶段测试
```

## 风险提示

⚠️ 本系统仅供参考，不构成投资建议
- 严格执行止损止盈
- 控制仓位风险
- 结合人工判断
- 定期回测验证
