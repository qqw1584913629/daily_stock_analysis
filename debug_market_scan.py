#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
调试全市场扫描 - 查看评分失败原因
"""
import sys
sys.path.insert(0, 'F:/GitHub/daily_stock_analysis')

from src.config import setup_env, get_config
setup_env()

from src.overnight_holding.screener import OvernightScreener
from src.logging_config import setup_logging
from datetime import datetime, timedelta

# 配置日志（调试模式）
setup_logging(log_prefix="market_scan_debug", debug=True)

def debug_single_stock(screener, candidate):
    """调试单只股票的评分过程"""
    from src.stock_analyzer import StockTrendAnalyzer

    print(f"\n{'='*60}")
    print(f"调试股票: {candidate.name}({candidate.code})")
    print(f"{'='*60}")

    try:
        # 1. 获取K线数据
        print(f"\n[1] 获取K线数据...")
        end_date = datetime.now().strftime('%Y-%m-%d')
        start_date = (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')
        print(f"    时间范围: {start_date} ~ {end_date}")

        df = screener.fetcher_manager.get_stock_data(
            candidate.code, start_date, end_date
        )

        if df is None:
            print(f"    ❌ 获取失败: df is None")
            return False

        if df.empty:
            print(f"    ❌ 获取失败: df is empty")
            return False

        print(f"    ✅ 获取成功: {len(df)} 条数据")
        print(f"    数据列: {df.columns.tolist()}")
        print(f"    最新数据:")
        print(df.tail(3))

        # 2. 趋势分析
        print(f"\n[2] 趋势分析...")
        analyzer = StockTrendAnalyzer()
        result = analyzer.analyze(df, candidate.code)

        print(f"    ✅ 分析成功")
        print(f"    评分: {result.signal_score:.2f}")
        print(f"    信号: {result.buy_signal.value}")
        print(f"    趋势: {result.trend_status.value}")
        print(f"    MA5: {result.ma5:.2f}")
        print(f"    MA10: {result.ma10:.2f}")
        print(f"    MA20: {result.ma20:.2f}")

        return True

    except Exception as e:
        print(f"    ❌ 异常: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        return False

def main():
    """主函数"""
    print("="*60)
    print("全市场扫描调试工具")
    print("="*60)

    # 创建扫描器
    config = get_config()
    screener = OvernightScreener(config)

    # Phase 1: 快速筛选
    print("\n[Phase 1] 快速筛选...")
    candidates = screener._phase1_quick_filter()
    print(f"筛选结果: {len(candidates)} 只候选股票")

    if not candidates:
        print("没有候选股票，退出")
        return

    # 调试前3只股票
    print(f"\n[Phase 2] 调试前3只股票的评分过程...")
    success_count = 0
    fail_count = 0

    for i, candidate in enumerate(candidates[:3], 1):
        if debug_single_stock(screener, candidate):
            success_count += 1
        else:
            fail_count += 1

    print(f"\n{'='*60}")
    print(f"调试完成")
    print(f"{'='*60}")
    print(f"成功: {success_count} 只")
    print(f"失败: {fail_count} 只")

    if fail_count > 0:
        print(f"\n可能的失败原因:")
        print(f"1. 数据源无法获取该股票的K线数据")
        print(f"2. 股票代码格式不正确")
        print(f"3. 网络连接问题")
        print(f"4. API限流")

if __name__ == "__main__":
    main()
