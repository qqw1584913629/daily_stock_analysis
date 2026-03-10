# -*- coding: utf-8 -*-
"""
多因子量化选股系统测试
"""

import sys
import os

# 添加项目根目录到路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.config import setup_env
setup_env()

import logging
from src.quantitative.multi_factor_screener import MultiFactorScreener

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def test_multi_factor_screener():
    """测试多因子选股器"""
    logger.info("=" * 60)
    logger.info("测试多因子量化选股系统")
    logger.info("=" * 60)

    try:
        # 创建选股器
        screener = MultiFactorScreener()
        logger.info("✓ 选股器初始化成功")

        # 执行快速模式选股（不含基本面，速度快）
        logger.info("\n开始执行快速模式选股...")
        report = screener.run_screening(
            include_fundamental=False,
            include_sentiment=False,
            max_workers=5  # 测试时使用较少线程
        )

        logger.info("\n" + "=" * 60)
        logger.info("选股报告")
        logger.info("=" * 60)
        print(report)

        logger.info("\n✓ 测试完成")

    except Exception as e:
        logger.error(f"✗ 测试失败: {e}", exc_info=True)
        return False

    return True


if __name__ == '__main__':
    success = test_multi_factor_screener()
    sys.exit(0 if success else 1)
