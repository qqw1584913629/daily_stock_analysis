# -*- coding: utf-8 -*-
"""
回测命令 - 处理 --backtest 参数
"""
import logging

from src.config import Config

logger = logging.getLogger(__name__)


def handle(args, config: Config) -> int:
    """运行回测（对历史分析结果进行评估）"""
    logger.info("模式: 回测")
    from src.services.backtest_service import BacktestService

    service = BacktestService()
    stats = service.run_backtest(
        code=getattr(args, 'backtest_code', None),
        force=getattr(args, 'backtest_force', False),
        eval_window_days=getattr(args, 'backtest_days', None),
    )
    logger.info(
        f"回测完成: processed={stats.get('processed')} saved={stats.get('saved')} "
        f"completed={stats.get('completed')} insufficient={stats.get('insufficient')} errors={stats.get('errors')}"
    )
    return 0