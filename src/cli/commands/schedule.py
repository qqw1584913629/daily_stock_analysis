# -*- coding: utf-8 -*-
"""
定时任务命令 - 处理 --schedule 参数
"""
import logging

from src.config import Config

logger = logging.getLogger(__name__)


def handle(args, config: Config, stock_codes=None) -> int:
    """启用定时任务模式，每日定时执行"""
    logger.info("模式: 定时任务")
    logger.info(f"每日执行时间: {config.schedule_time}")

    # Determine whether to run immediately:
    # Command line arg --no-run-immediately overrides config if present.
    # Otherwise use config (defaults to True).
    should_run_immediately = config.schedule_run_immediately
    if getattr(args, 'no_run_immediately', False):
        should_run_immediately = False

    logger.info(f"启动时立即执行: {should_run_immediately}")

    from src.scheduler import run_with_schedule
    from src.cli.commands.analyze import run_full_analysis

    def scheduled_task():
        run_full_analysis(config, args, stock_codes)

    run_with_schedule(
        task=scheduled_task,
        schedule_time=config.schedule_time,
        run_immediately=should_run_immediately
    )
    return 0