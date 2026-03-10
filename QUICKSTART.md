# 多因子量化选股系统 - 快速开始

## 🚀 快速开始

### 1. 验证安装

确保所有依赖已安装：

```bash
# 检查Python环境
python --version  # 需要 Python 3.8+

# 检查必要的包
pip list | grep -E "akshare|pandas|numpy|pyyaml"
```

### 2. 运行测试

```bash
# 运行功能测试
python tests/test_multi_factor.py
```

### 3. 实际使用

#### 快速模式（推荐盘中使用）

```bash
# 不含基本面分析，速度快（~65秒）
python main.py --multi-factor --quick-mode
```

#### 完整模式（推荐收盘后使用）

```bash
# 包含所有因子，分析全面（~125秒）
python main.py --multi-factor
```

#### 不推送通知

```bash
python main.py --multi-factor --quick-mode --no-notify
```

## 📊 预期输出

运行后会生成类似以下的报告：

```markdown
# 多因子量化选股报告

**生成时间**: 2026-03-10 15:30:00
**选股模式**: 快速扫描
**选股数量**: 30 只

## 一、综合排名 TOP 30

| 排名 | 代码 | 名称 | 综合得分 | 技术 | 基本面 | 资金 | 情绪 |
|-----|------|------|---------|------|-------|------|------|
| 1 | 600519 | 贵州茅台 | 85.32 | 32.5 | 23.8 | 18.2 | 10.8 |
| 2 | 000858 | 五粮液 | 82.15 | 30.2 | 22.5 | 17.8 | 11.6 |
...

## 风险提示
- 本报告仅供参考，不构成投资建议
- 量化模型存在局限性，请结合市场环境判断
- 投资有风险，入市需谨慎
```

## ⚙️ 自定义配置

### 调整因子权重

编辑 `src/quantitative/config/factor_config.yaml`：

```yaml
weights:
  technical: 0.35      # 技术面权重
  fundamental: 0.25    # 基本面权重
  capital: 0.20        # 资金面权重
  sentiment: 0.20      # 情绪面权重
```

### 调整筛选条件

编辑 `src/quantitative/config/screening_config.yaml`：

```yaml
pre_filter:
  market_cap:
    min: 50      # 最小流通市值（亿）
    max: 500     # 最大流通市值（亿）
  turnover_rate:
    min: 3.0     # 最小换手率（%）
  volume_ratio:
    min: 1.0     # 最小量比
  change_pct:
    min: -2.0    # 最小涨跌幅（%）
    max: 9.9     # 最大涨跌幅（%）
```

## 🔧 常见问题

### Q1: 运行时间过长怎么办？

**A**: 使用快速模式，或减少并发线程数：

```python
# 在 multi_factor_screener.py 中修改
screener.run_screening(max_workers=5)  # 默认10
```

### Q2: 如何只看某个行业的股票？

**A**: 在 `screening_config.yaml` 中添加行业过滤（需要扩展代码）

### Q3: 数据获取失败怎么办？

**A**:
1. 检查网络连接
2. 检查AkShare是否正常工作
3. 查看日志中的具体错误信息

### Q4: 如何保存报告到文件？

**A**: 使用独立运行模式：

```bash
python -m src.quantitative.multi_factor_screener --full --output report.md
```

## 📈 使用建议

### 盘中使用（交易时段）

```bash
# 09:45 早盘扫描
python main.py --multi-factor --quick-mode

# 13:30 下午开盘扫描
python main.py --multi-factor --quick-mode
```

### 收盘后使用

```bash
# 15:30 收盘后全面分析
python main.py --multi-factor
```

### 定时任务（未来扩展）

可以配合系统定时任务（cron/Task Scheduler）实现自动化：

```bash
# Linux/Mac - crontab
45 9 * * 1-5 cd /path/to/project && python main.py --multi-factor --quick-mode
30 15 * * 1-5 cd /path/to/project && python main.py --multi-factor

# Windows - Task Scheduler
# 创建定时任务，执行上述命令
```

## 🎯 最佳实践

1. **首次使用**：先运行测试，确保功能正常
2. **参数调优**：根据实际效果调整筛选条件和因子权重
3. **结合使用**：与一夜持股法、大盘复盘等功能配合使用
4. **风险控制**：选股结果仅供参考，需结合自己的判断
5. **定期回顾**：定期检查选股效果，优化参数

## 📚 进阶使用

### 与其他功能组合

```bash
# 先运行多因子选股，再对TOP股票进行详细分析
python main.py --multi-factor --quick-mode
python main.py --stocks 600519,000858,000001

# 先运行大盘复盘，再进行选股
python main.py --market-review
python main.py --multi-factor
```

### 批量测试不同参数

创建脚本测试不同配置的效果：

```bash
#!/bin/bash
# test_configs.sh

# 测试不同市值区间
sed -i 's/min: 50/min: 100/' src/quantitative/config/screening_config.yaml
python main.py --multi-factor --quick-mode > report_100_500.md

sed -i 's/min: 100/min: 50/' src/quantitative/config/screening_config.yaml
sed -i 's/max: 500/max: 300/' src/quantitative/config/screening_config.yaml
python main.py --multi-factor --quick-mode > report_50_300.md
```

## 🆘 获取帮助

1. 查看详细文档：`src/quantitative/README.md`
2. 查看实现总结：`IMPLEMENTATION_SUMMARY.md`
3. 查看代码注释：各模块文件中的详细注释
4. 提交Issue：在GitHub仓库提交问题

## ⚠️ 重要提示

- **免责声明**：本系统仅供学习和参考，不构成投资建议
- **风险提示**：量化模型存在局限性，不保证收益
- **数据依赖**：依赖第三方数据源，可能存在延迟或错误
- **合规使用**：请遵守相关法律法规，不得用于非法用途

---

**祝您使用愉快！** 🎉
