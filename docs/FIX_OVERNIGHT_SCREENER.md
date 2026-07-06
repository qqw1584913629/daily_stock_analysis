# 一夜持股筛选器数据获取修复

## 问题描述

运行一夜持股筛选器时，AkShare 数据源持续报错：
```
('Connection aborted.', RemoteDisconnected('Remote end closed connection without response'))
```

**根本原因**：
1. AkShare 调用东方财富 API (`ak.stock_zh_a_spot_em()`) 时网络连接被远程服务器关闭
2. 没有设置超时参数，导致长时间挂起
3. 缺少备用数据源，单点故障导致整个筛选器不可用

## 修复方案

### 1. 增强 AkShare 重试机制

**文件**: `data_provider/akshare_fetcher.py`

**改进**：
- 重试次数：2次 → 3次
- 超时控制：添加 30秒 socket 超时
- 等待策略：指数退避 (3s → 9s → 10s)
- 错误提示：增加诊断建议

**代码变更**：
```python
# 设置 socket 超时
import socket
old_timeout = socket.getdefaulttimeout()
socket.setdefaulttimeout(30)  # 30秒超时

try:
    df = ak.stock_zh_a_spot_em()
finally:
    socket.setdefaulttimeout(old_timeout)
```

### 2. 添加 Tushare 备用数据源

**文件**: `src/overnight_holding/screener.py`

**改进**：
- 当 AkShare 失败时，自动切换到 Tushare
- 使用 `daily()` 接口（无需高级权限）
- 兼容两种数据格式的解析

**数据源优先级**：
```
AkShare (东方财富) → Tushare (基础接口)
```

**代码逻辑**：
```python
# 1. 尝试 AkShare
df = akshare_fetcher.get_all_realtime_quotes_df()

# 2. 失败时切换到 Tushare
if df is None or df.empty:
    df = tushare_fetcher._api.daily(trade_date=today)
```

### 3. 统一数据格式解析

**支持两种数据格式**：

| 字段 | AkShare | Tushare |
|------|---------|---------|
| 代码 | `代码` | `ts_code` (需拆分) |
| 名称 | `名称` | 无（设为空） |
| 价格 | `最新价` | `close` |
| 涨跌幅 | `涨跌幅` | `pct_chg` |
| 量比 | `量比` | 无（默认1.0） |
| 换手率 | `换手率` | 无（默认5.0） |
| 流通市值 | `流通市值` | `circ_mv` |

**注意事项**：
- Tushare `daily` 接口不包含实时量比和换手率
- 使用默认值可能导致筛选结果不准确
- 建议在交易时间使用，确保数据时效性

## 测试结果

### 测试脚本
```bash
python test_overnight_screener.py
```

### 测试输出
```
[OK] 成功获取 5480 只股票的行情数据
数据来源: RealtimeSource.TUSHARE

涨跌幅分布:
  跌停        :    10 只 ( 0.18%)
  跌幅>5%     :   136 只 ( 2.48%)
  跌幅3-5%    :   329 只 ( 6.00%)
  跌幅0-3%    :  2019 只 (36.84%)
  涨幅0-3%    :  2501 只 (45.64%)
  涨幅3-5%    :   266 只 ( 4.85%)
  涨幅5-7%    :   112 只 ( 2.04%)
  涨幅7-10%   :    47 只 ( 0.86%)
  涨停        :    60 只 ( 1.09%)
```

## 使用建议

### 1. 网络问题排查

如果 AkShare 持续失败：
```bash
# 检查网络连接
ping quote.eastmoney.com

# 检查是否被限流
curl -I http://quote.eastmoney.com
```

### 2. Tushare 配置

确保 `.env` 中配置了 Tushare Token：
```bash
TUSHARE_TOKEN=your_token_here
```

获取 Token：https://tushare.pro/register

### 3. 数据质量说明

**AkShare（推荐）**：
- ✅ 实时数据，包含量比、换手率
- ✅ 无需 Token
- ❌ 可能被反爬限制

**Tushare（备用）**：
- ✅ 稳定可靠
- ✅ 包含涨跌幅、市值
- ❌ 缺少实时量比、换手率
- ❌ 需要 Token

## 后续优化建议

1. **增加更多备用数据源**
   - Efinance（东方财富官方库）
   - 新浪财经接口
   - 腾讯财经接口

2. **实现数据源健康检查**
   - 定期探测数据源可用性
   - 动态调整优先级

3. **缓存优化**
   - 增加本地缓存持久化
   - 支持离线模式

4. **监控告警**
   - 数据源失败率统计
   - 自动告警通知

## 相关文件

- `data_provider/akshare_fetcher.py` - AkShare 数据源
- `data_provider/tushare_fetcher.py` - Tushare 数据源
- `src/overnight_holding/screener.py` - 筛选器主逻辑
- `test_overnight_screener.py` - 测试脚本

## 版本信息

- 修复日期: 2026-03-16
- 影响版本: v1.x
- 修复类型: Bug Fix + Enhancement
