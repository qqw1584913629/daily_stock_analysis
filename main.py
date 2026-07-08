# -*- coding: utf-8 -*-
"""
===================================
A股自选股智能分析系统 - 主调度程序
===================================

职责：
1. 协调各模块完成股票分析流程
2. 实现低并发的线程池调度
3. 全局异常处理，确保单股失败不影响整体
4. 提供命令行入口

使用方式：
    python main.py              # 正常运行
    python main.py --debug      # 调试模式
    python main.py --dry-run    # 仅获取数据不分析

交易理念（已融入分析）：
- 严进策略：不追高，乖离率 > 5% 不买入
- 趋势交易：只做 MA5>MA10>MA20 多头排列
- 效率优先：关注筹码集中度好的股票
- 买点偏好：缩量回踩 MA5/MA10 支撑
"""
import os

from src.config import setup_env

setup_env()

if os.getenv("GITHUB_ACTIONS") != "true" and os.getenv("USE_PROXY", "false").lower() == "true":
    proxy_host = os.getenv("PROXY_HOST", "127.0.0.1")
    proxy_port = os.getenv("PROXY_PORT", "10809")
    proxy_url = f"http://{proxy_host}:{proxy_port}"
    os.environ["http_proxy"] = proxy_url
    os.environ["https_proxy"] = proxy_url

import logging
import sys
import time
from datetime import datetime

from data_provider.base import canonical_stock_code
from src.cli.args import parse_arguments
from src.config import get_config
from src.logging_config import setup_logging


logger = logging.getLogger(__name__)


def main() -> int:
    """
    主入口函数

    Returns:
        退出码（0 表示成功）
    """
    args = parse_arguments()
    config = get_config()

    setup_logging(log_prefix="stock_analysis", debug=args.debug, log_dir=config.log_dir)

    logger.info("=" * 60)
    logger.info("A股自选股智能分析系统 启动")
    logger.info(f"运行时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 60)

    warnings = config.validate()
    for warning in warnings:
        logger.warning(warning)

    stock_codes = None
    if args.stocks:
        stock_codes = [canonical_stock_code(c) for c in args.stocks.split(',') if (c or "").strip()]
        logger.info(f"使用命令行指定的股票列表: {stock_codes}")

    if args.webui:
        args.serve = True
    if args.webui_only:
        args.serve_only = True

    if config.webui_enabled and not (args.serve or args.serve_only):
        args.serve = True

    start_serve = (args.serve or args.serve_only) and os.getenv("GITHUB_ACTIONS") != "true"

    if start_serve:
        if args.host == '0.0.0.0' and os.getenv('WEBUI_HOST'):
            args.host = os.getenv('WEBUI_HOST')
        if args.port == 8000 and os.getenv('WEBUI_PORT'):
            args.port = int(os.getenv('WEBUI_PORT'))

    if start_serve:
        from src.cli.commands.serve import handle as handle_serve

        handle_serve(args, config)

    if args.serve_only:
        logger.info("模式: 仅 Web 服务")
        logger.info(f"Web 服务运行中: http://{args.host}:{args.port}")
        logger.info("通过 /api/v1/analysis/stock/{code} 接口触发分析")
        logger.info(f"API 文档: http://{args.host}:{args.port}/docs")
        logger.info("按 Ctrl+C 退出...")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("\n用户中断，程序退出")
        return 0

    try:
        if (
            getattr(args, 'scan_market', False)
            or getattr(args, 'multi_factor', False)
            or getattr(args, 'overnight', False)
        ):
            from src.cli.commands.screening import handle as handle_screening

            return handle_screening(args, config)

        if getattr(args, 'golden_cross', False):
            from src.cli.commands.golden_cross import handle as handle_golden_cross

            return handle_golden_cross(args, config)

        if getattr(args, 'news_intel', False) or getattr(args, 'news_intel_once', False) or getattr(
            args, 'news_intel_backfill', None
        ):
            from src.cli.commands.news_intel import handle as handle_news_intel

            return handle_news_intel(args, config)

        if getattr(args, 'discover_from_news', False):
            from src.cli.commands.discover_from_news import handle as handle_discover_from_news

            return handle_discover_from_news(args, config)

        if getattr(args, 'discover_backtest', False):
            from src.cli.commands.discover_backtest import handle as handle_discover_backtest

            return handle_discover_backtest(args, config)

        if getattr(args, 'backtest', False):
            from src.cli.commands.backtest import handle as handle_backtest

            return handle_backtest(args, config)

        if args.market_review:
            from src.cli.commands.market_review import handle as handle_market_review

            return handle_market_review(args, config)

        if args.schedule or config.schedule_enabled:
            from src.cli.commands.schedule import handle as handle_schedule

            return handle_schedule(args, config, stock_codes)

        from src.cli.commands.analyze import run_full_analysis

        if config.run_immediately:
            run_full_analysis(config, args, stock_codes)
        else:
            logger.info("配置为不立即运行分析 (RUN_IMMEDIATELY=false)")

        logger.info("\n程序执行完成")

        keep_running = start_serve and not (args.schedule or config.schedule_enabled)
        if keep_running:
            logger.info("API 服务运行中 (按 Ctrl+C 退出)...")
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass

        return 0

    except KeyboardInterrupt:
        logger.info("\n用户中断，程序退出")
        return 130

    except Exception as e:
        logger.exception(f"程序执行失败: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
