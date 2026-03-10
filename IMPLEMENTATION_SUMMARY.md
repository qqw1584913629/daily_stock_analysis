# 新闻数量配置优化 - 实施总结

## 实施日期
2026-03-10

## 变更概述
将硬编码的新闻获取数量改为可配置参数，支持通过环境变量和 Web UI 灵活调整。

## 修改文件清单

### 1. 配置文件
- ✅ `.env.example` - 添加了 `NEWS_MAX_RESULTS` 和 `NEWS_COMPREHENSIVE_MAX` 配置示例
- ✅ `src/config.py` - 添加了配置字段和环境变量加载逻辑

### 2. 核心服务
- ✅ `src/search_service.py` - 修改 `SearchService.__init__()` 接收新参数，更新 `search_stock_news()` 和 `search_comprehensive_intel()` 方法使用配置值

### 3. 调用方更新
- ✅ `main.py` - 传递新配置参数到 SearchService
- ✅ `src/core/pipeline.py` - 传递新配置参数，移除硬编码的 `max_results=5`
- ✅ `src/agent/tools/search_tools.py` - 传递新配置参数，移除硬编码的 `max_results=5`
- ✅ `bot/commands/market.py` - 传递新配置参数
- ⚠️ `src/market_analyzer.py` - 保持 `max_results=3`（市场分析适合较少数量）

### 4. Web UI 配置
- ✅ `src/core/config_registry.py` - 添加了 `NEWS_MAX_RESULTS` 和 `NEWS_COMPREHENSIVE_MAX` 字段定义

## 配置参数说明

### NEWS_MAX_RESULTS
- **默认值**: 10
- **范围**: 1-50
- **说明**: 单次搜索最大新闻数量
- **建议**: 5-20条

### NEWS_COMPREHENSIVE_MAX
- **默认值**: 5
- **范围**: 1-20
- **说明**: 综合情报每个维度的最大数量
- **建议**: 3-10条

## 验证测试

### 配置加载测试
```bash
python -c "from src.config import get_config; c=get_config(); print(f'news_max_results={c.news_max_results}, news_comprehensive_max={c.news_comprehensive_max}')"
```
**结果**: ✅ 通过 - `news_max_results=10, news_comprehensive_max=5`

### SearchService 初始化测试
**结果**: ✅ 通过 - SearchService 正确使用配置参数

## 使用方法

### 方式一：环境变量配置
在 `.env` 文件中添加：
```bash
NEWS_MAX_RESULTS=15
NEWS_COMPREHENSIVE_MAX=8
```

### 方式二：Web UI 配置
1. 启动 Web 服务：`python main.py --web`
2. 访问设置页面
3. 在"数据源配置"区域找到新增字段并修改

## 改进收益

1. **灵活性** ✅ - 用户可根据需求调整新闻数量（5-50条）
2. **统一管理** ✅ - 所有新闻数量配置集中管理
3. **向后兼容** ✅ - 默认值保持合理（10条）
4. **Web 可配置** ✅ - 支持通过 Web UI 动态调整
5. **性能可控** ✅ - 可根据 API 配额调整数量

## 实施状态
✅ **已完成** - 所有计划中的修改已实施并通过测试
