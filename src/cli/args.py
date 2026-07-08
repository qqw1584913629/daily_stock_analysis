# -*- coding: utf-8 -*-
"""
命令行参数解析模块
"""
import argparse


def parse_arguments() -> argparse.Namespace:
    """解析命令行参数"""
    parser = argparse.ArgumentParser(
        description='A股自选股智能分析系统',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
示例:
  python main.py                    # 正常运行
  python main.py --debug            # 调试模式
  python main.py --dry-run          # 仅获取数据，不进行 AI 分析
  python main.py --stocks 600519,000001  # 指定分析特定股票
  python main.py --no-notify        # 不发送推送通知
  python main.py --single-notify    # 启用单股推送模式（每分析完一只立即推送）
  python main.py --schedule         # 启用定时任务模式
  python main.py --market-review    # 仅运行大盘复盘
  python main.py --scan-market      # 扫描全市场股票并评分
  python main.py --scan-market --min-score 70 --top-n 30  # 自定义评分阈值和数量
  python main.py --multi-factor     # 运行多因子量化选股（完整模式）
  python main.py --multi-factor --quick-mode  # 运行多因子量化选股（快速模式，盘中使用）
        '''
    )

    parser.add_argument(
        '--debug',
        action='store_true',
        help='启用调试模式，输出详细日志'
    )

    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='仅获取数据，不进行 AI 分析'
    )

    parser.add_argument(
        '--stocks',
        type=str,
        help='指定要分析的股票代码，逗号分隔（覆盖配置文件）'
    )

    parser.add_argument(
        '--no-notify',
        action='store_true',
        help='不发送推送通知'
    )

    parser.add_argument(
        '--single-notify',
        action='store_true',
        help='启用单股推送模式：每分析完一只股票立即推送，而不是汇总推送'
    )

    parser.add_argument(
        '--workers',
        type=int,
        default=None,
        help='并发线程数（默认使用配置值）'
    )

    parser.add_argument(
        '--schedule',
        action='store_true',
        help='启用定时任务模式，每日定时执行'
    )

    parser.add_argument(
        '--no-run-immediately',
        action='store_true',
        help='定时任务启动时不立即执行一次'
    )

    parser.add_argument(
        '--market-review',
        action='store_true',
        help='仅运行大盘复盘分析'
    )

    parser.add_argument(
        '--no-market-review',
        action='store_true',
        help='跳过大盘复盘分析'
    )

    parser.add_argument(
        '--force-run',
        action='store_true',
        help='跳过交易日检查，强制执行全量分析（Issue #373）'
    )

    parser.add_argument(
        '--webui',
        action='store_true',
        help='启动 Web 管理界面'
    )

    parser.add_argument(
        '--webui-only',
        action='store_true',
        help='仅启动 Web 服务，不执行自动分析'
    )

    parser.add_argument(
        '--serve',
        action='store_true',
        help='启动 FastAPI 后端服务（同时执行分析任务）'
    )

    parser.add_argument(
        '--serve-only',
        action='store_true',
        help='仅启动 FastAPI 后端服务，不自动执行分析'
    )

    parser.add_argument(
        '--port',
        type=int,
        default=8000,
        help='FastAPI 服务端口（默认 8000）'
    )

    parser.add_argument(
        '--host',
        type=str,
        default='0.0.0.0',
        help='FastAPI 服务监听地址（默认 0.0.0.0）'
    )

    parser.add_argument(
        '--no-context-snapshot',
        action='store_true',
        help='不保存分析上下文快照'
    )

    # === Backtest ===
    parser.add_argument(
        '--backtest',
        action='store_true',
        help='运行回测（对历史分析结果进行评估）'
    )

    parser.add_argument(
        '--backtest-code',
        type=str,
        default=None,
        help='仅回测指定股票代码'
    )

    parser.add_argument(
        '--backtest-days',
        type=int,
        default=None,
        help='回测评估窗口（交易日数，默认使用配置）'
    )

    parser.add_argument(
        '--backtest-force',
        action='store_true',
        help='强制回测（即使已有回测结果也重新计算）'
    )

    parser.add_argument(
        '--overnight',
        action='store_true',
        help='运行一夜持股法筛选'
    )

    parser.add_argument(
        '--scan-market',
        action='store_true',
        help='扫描全市场股票并评分'
    )

    parser.add_argument(
        '--min-score',
        type=float,
        default=60.0,
        help='最低评分阈值（默认60分）'
    )

    parser.add_argument(
        '--top-n',
        type=int,
        default=50,
        help='返回前N只股票（默认50只）'
    )

    parser.add_argument(
        '--multi-factor',
        action='store_true',
        help='运行多因子量化选股'
    )

    parser.add_argument(
        '--quick-mode',
        action='store_true',
        help='快速模式（不含基本面分析，适合盘中）'
    )

    parser.add_argument(
        '--with-sentiment',
        action='store_true',
        help='启用新闻情绪分析（耗时较长）'
    )

    parser.add_argument(
        '--golden-cross',
        action='store_true',
        help='Run full-market golden-cross/death-cross screening'
    )

    parser.add_argument(
        '--ma-long',
        type=int,
        default=None,
        help='Long moving-average period for golden-cross screening'
    )

    parser.add_argument(
        '--lookback',
        type=int,
        default=None,
        help='Lookback days for golden-cross/death-cross detection'
    )

    parser.add_argument(
        '--golden-min-score',
        type=float,
        default=None,
        help='Minimum score for golden-cross screening results'
    )

    parser.add_argument(
        '--golden-top-n',
        type=int,
        default=None,
        help='Maximum number of golden-cross screening results'
    )

    parser.add_argument(
        '--signal-type',
        type=str,
        choices=['golden_cross', 'death_cross', 'all'],
        default=None,
        help='Filter golden-cross screening by signal type'
    )

    parser.add_argument(
        '--news-intel',
        action='store_true',
        help='Run news intelligence monitoring continuously'
    )

    parser.add_argument(
        '--news-intel-once',
        action='store_true',
        help='Run one news intelligence collection/analysis pass'
    )

    parser.add_argument(
        '--news-intel-backfill',
        type=int,
        metavar='HOURS',
        help='Backfill news intelligence for the latest HOURS hours'
    )

    parser.add_argument(
        '--discover-from-news',
        action='store_true',
        help='Discover stock candidates from FastBull express news'
    )

    parser.add_argument(
        '--discover-backtest',
        action='store_true',
        help='Backtest stored FastBull discovery signal snapshots'
    )

    parser.add_argument(
        '--news-limit',
        type=int,
        default=None,
        help='Maximum cached FastBull news items to scan; 0 scans all local 7-day cache'
    )

    parser.add_argument(
        '--discover-top-n',
        type=int,
        default=None,
        help='Maximum number of news-driven stock candidates'
    )

    parser.add_argument(
        '--discover-backtest-days',
        type=int,
        default=30,
        help='Discovery snapshot lookback days for --discover-backtest'
    )

    parser.add_argument(
        '--discover-backtest-horizon',
        type=int,
        default=5,
        help='Forward trading-day window for --discover-backtest'
    )

    parser.add_argument(
        '--discover-backtest-limit',
        type=int,
        default=1000,
        help='Maximum discovery snapshots to backtest'
    )

    parser.add_argument(
        '--discover-backtest-code',
        type=str,
        default=None,
        help='Backtest only one stock code from discovery snapshots'
    )

    parser.add_argument(
        '--discover-backtest-entry-delay',
        type=int,
        default=None,
        help='Trading-day delay before entry, e.g. 1 for T+1'
    )

    parser.add_argument(
        '--discover-backtest-min-hold-days',
        type=int,
        default=None,
        help='Minimum trading days to hold before exits are allowed'
    )

    parser.add_argument(
        '--discover-backtest-fill-mode',
        type=str,
        choices=['trigger', 'close', 'next_open'],
        default=None,
        help='Execution fill mode for discovery backtests'
    )

    parser.add_argument(
        '--discover-backtest-slippage-bps',
        type=float,
        default=None,
        help='Per-side slippage in basis points for discovery backtests'
    )

    parser.add_argument(
        '--discover-backtest-commission-bps',
        type=float,
        default=None,
        help='Per-side commission in basis points for discovery backtests'
    )

    parser.add_argument(
        '--discover-backtest-stamp-tax-bps',
        type=float,
        default=None,
        help='Exit stamp tax in basis points for discovery backtests'
    )

    parser.add_argument(
        '--discover-backtest-signal-expiry-days',
        type=int,
        default=None,
        help='Override signal validity window in trading days; 0 keeps stored trade-plan validity'
    )

    parser.add_argument(
        '--discover-backtest-max-positions',
        type=int,
        default=None,
        help='Maximum concurrent open positions in discovery backtests'
    )

    parser.add_argument(
        '--discover-backtest-max-new-positions-per-day',
        type=int,
        default=None,
        help='Maximum new positions opened on the same trading day'
    )

    parser.add_argument(
        '--discover-backtest-max-position-pct',
        type=int,
        default=None,
        help='Maximum position size per accepted discovery signal'
    )

    parser.add_argument(
        '--discover-backtest-max-industry-position-pct',
        type=int,
        default=None,
        help='Maximum total exposure for one industry or sector'
    )

    parser.add_argument(
        '--discover-backtest-reduce-after-losses',
        type=int,
        default=None,
        help='Reduce position size after this many consecutive realized losses'
    )

    parser.add_argument(
        '--discover-backtest-reduced-position-pct',
        type=int,
        default=None,
        help='Reduced position size applied after the consecutive-loss threshold is hit'
    )

    parser.add_argument(
        '--discover-backtest-weak-market-max-total-exposure-pct',
        type=int,
        default=None,
        help='Maximum total exposure allowed when the market is weak'
    )

    parser.add_argument(
        '--discover-backtest-weak-market-max-position-pct',
        type=int,
        default=None,
        help='Maximum single-position size allowed when the market is weak'
    )

    discover_backtest_weak_market_group = parser.add_mutually_exclusive_group()
    discover_backtest_weak_market_group.add_argument(
        '--discover-backtest-weak-market-skip-entries',
        dest='discover_backtest_weak_market_skip_entries',
        action='store_true',
        default=None,
        help='Skip new entries entirely when the market is weak'
    )
    discover_backtest_weak_market_group.add_argument(
        '--discover-backtest-weak-market-allow-entries',
        dest='discover_backtest_weak_market_skip_entries',
        action='store_false',
        help='Allow reduced weak-market entries'
    )

    discover_backtest_dedupe_group = parser.add_mutually_exclusive_group()
    discover_backtest_dedupe_group.add_argument(
        '--discover-backtest-dedupe',
        dest='discover_backtest_dedupe',
        action='store_true',
        default=None,
        help='Dedupe same-stock same-day discovery signals before backtesting'
    )
    discover_backtest_dedupe_group.add_argument(
        '--discover-backtest-no-dedupe',
        dest='discover_backtest_dedupe',
        action='store_false',
        help='Keep every same-stock same-day discovery signal in the backtest'
    )

    parser.add_argument(
        '--feed-mode',
        type=str,
        choices=['all', 'recommend'],
        default='all',
        help='FastBull feed mode for news discovery'
    )

    discovery_market_group = parser.add_mutually_exclusive_group()
    discovery_market_group.add_argument(
        '--market-confirm',
        dest='market_confirm',
        action='store_true',
        default=None,
        help='Enable realtime market confirmation in news discovery'
    )
    discovery_market_group.add_argument(
        '--no-market-confirm',
        dest='market_confirm',
        action='store_false',
        help='Skip realtime market confirmation in news discovery'
    )

    return parser.parse_args()
