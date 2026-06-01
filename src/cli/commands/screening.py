# -*- coding: utf-8 -*-
"""选股筛选命令 - 处理 --scan-market / --multi-factor / --overnight 参数"""
import logging

from src.config import Config

logger = logging.getLogger(__name__)


def handle(args, config: Config) -> int:
    """根据参数分发到对应的选股/筛选模式"""
    # 全市场股票扫描
    if getattr(args, 'scan_market', False):
        return _handle_scan_market(args, config)

    # 多因子量化选股
    if getattr(args, 'multi_factor', False):
        return _handle_multi_factor(args, config)

    # 一夜持股法筛选
    if getattr(args, 'overnight', False):
        return _handle_overnight(args, config)

    raise ValueError("screening.handle 被调用但未匹配到任何选股模式")


def _handle_scan_market(args, config: Config) -> int:
    """全市场股票扫描"""
    logger.info("模式: 全市场股票扫描")
    from src.overnight_holding.screener import OvernightScreener
    from src.notification import NotificationService

    screener = OvernightScreener(config)

    # 扫描和评分
    high_score_stocks = screener.scan_and_score_market(
        min_score=args.min_score,
        top_n=args.top_n,
        use_phase1_filter=True  # 使用快速筛选
    )

    # 生成报告
    report = screener.generate_market_scan_report(high_score_stocks)
    logger.info(f"\n{report}")

    # 推送通知
    if not args.no_notify:
        notifier = NotificationService()
        if notifier.is_available():
            if notifier.send(report):
                logger.info("扫描报告已推送")
            else:
                logger.warning("扫描报告推送失败")
        else:
            logger.warning("通知服务不可用，跳过推送")

    return 0


def _handle_multi_factor(args, config: Config) -> int:
    """多因子量化选股"""
    logger.info("模式: 多因子量化选股")
    from src.quantitative.multi_factor_screener import MultiFactorScreener
    from src.notification import NotificationService

    screener = MultiFactorScreener(config)

    # 执行选股（根据模式选择是否包含基本面）
    quick_mode = getattr(args, 'quick_mode', False)
    with_sentiment = getattr(args, 'with_sentiment', False)
    report = screener.run_screening(
        include_fundamental=not quick_mode,
        include_sentiment=with_sentiment,
        max_workers=3
    )

    logger.info(f"\n{report}")

    # 推送通知
    if not args.no_notify:
        notifier = NotificationService()
        if notifier.is_available():
            if notifier.send(report):
                logger.info("选股报告已推送")
            else:
                logger.warning("选股报告推送失败")
        else:
            logger.warning("通知服务不可用，跳过推送")

    return 0


def _handle_overnight(args, config: Config) -> int:
    """一夜持股法筛选"""
    logger.info("模式: 一夜持股法筛选")
    from src.overnight_holding.screener import OvernightScreener
    from src.notification import NotificationService

    screener = OvernightScreener(config)
    candidates = screener.screen_stocks()

    # 生成报告
    report = screener.generate_report(candidates)
    logger.info(f"\n{report}")

    # 推送通知
    if not args.no_notify:
        notifier = NotificationService()
        if notifier.is_available():
            if notifier.send(report):
                logger.info("选股报告已推送")
            else:
                logger.warning("选股报告推送失败")
        else:
            logger.warning("通知服务不可用，跳过推送")

    return 0