# -*- coding: utf-8 -*-
"""
多因子量化选股器 - 主入口
"""

import logging
from typing import List, Dict, Optional
from dataclasses import dataclass
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import yaml
import os

from data_provider.base import DataFetcherManager
from data_provider.realtime_types import UnifiedRealtimeQuote
from src.config import get_config
from .factor_calculator import FactorCalculator
from .factor_normalizer import FactorNormalizer
from .report_generator import ReportGenerator

logger = logging.getLogger(__name__)


@dataclass
class StockFactorScore:
    """股票因子得分"""
    code: str
    name: str
    technical_score: float = 0.0
    fundamental_score: float = 0.0
    capital_score: float = 0.0
    sentiment_score: float = 0.0
    composite_score: float = 0.0


class MultiFactorScreener:
    """
    多因子量化选股器

    核心功能：
    1. 全市场快速预筛选
    2. 并发计算各维度因子得分
    3. 因子标准化与加权评分
    4. 生成选股报告
    """

    def __init__(self, config=None):
        """初始化"""
        self.config = config or get_config()
        self.fetcher_manager = DataFetcherManager()

        # 加载筛选配置
        config_path = os.path.join(
            os.path.dirname(__file__), 'config', 'screening_config.yaml'
        )
        with open(config_path, 'r', encoding='utf-8') as f:
            self.screening_config = yaml.safe_load(f)

        # 初始化各模块
        self.factor_calculator = FactorCalculator()
        self.normalizer = FactorNormalizer()
        self.report_generator = ReportGenerator()

        logger.info("多因子量化选股器初始化完成")

    def run_screening(
        self,
        include_fundamental: bool = True,
        include_sentiment: bool = False,
        max_workers: int = 3  # 降低并发数，避免API限流
    ) -> str:
        """
        执行完整选股流程

        Args:
            include_fundamental: 是否包含基本面分析（盘中可关闭以提速）
            include_sentiment: 是否包含情绪分析（耗时，仅收盘后建议开启）
            max_workers: 并发线程数

        Returns:
            Markdown格式报告
        """
        logger.info("=" * 60)
        logger.info("开始多因子量化选股")
        logger.info(f"基本面分析: {'开启' if include_fundamental else '关闭'}")
        logger.info(f"情绪分析: {'开启' if include_sentiment else '关闭'}")
        logger.info("=" * 60)

        # Phase 1: 快速预筛选
        candidates = self._phase1_quick_filter()
        if not candidates:
            logger.warning("预筛选后无候选股票")
            return "# 多因子量化选股报告\n\n**无符合条件的股票**"

        logger.info(f"预筛选完成，候选股票: {len(candidates)} 只")

        # Phase 2: 并发因子计算
        factor_scores = self._phase2_calculate_factors(
            candidates,
            include_fundamental,
            include_sentiment,
            max_workers
        )

        if not factor_scores:
            logger.warning("因子计算后无有效股票")
            return "# 多因子量化选股报告\n\n**无符合条件的股票**"

        logger.info(f"因子计算完成，有效股票: {len(factor_scores)} 只")

        # Phase 3: 因子标准化与加权
        results = self._phase3_normalize_and_score(factor_scores)

        # Phase 4: 排序输出
        results = sorted(results, key=lambda x: x['composite_score'], reverse=True)
        top_n = self.screening_config['output']['top_n']
        results = results[:top_n]

        logger.info(f"选股完成，TOP {len(results)} 只股票")

        # 生成报告
        mode = "full" if include_fundamental else "quick"
        report = self.report_generator.generate_markdown_report(results, mode)

        return report

    def _phase1_quick_filter(self) -> List[UnifiedRealtimeQuote]:
        """
        Phase 1: 快速预筛选

        Returns:
            候选股票列表
        """
        logger.info("Phase 1: 快速预筛选...")

        # 获取全市场行情（复用OvernightScreener的方法）
        all_quotes = self._get_all_stock_quotes()
        if not all_quotes:
            logger.error("无法获取市场行情")
            return []

        logger.info(f"获取全市场行情: {len(all_quotes)} 只股票")

        # 应用筛选条件
        cfg = self.screening_config['pre_filter']
        candidates = []

        for quote in all_quotes:
            # 基础条件过滤
            if not self._check_basic_conditions(quote, cfg):
                continue

            candidates.append(quote)

        return candidates

    def _check_basic_conditions(self, quote: UnifiedRealtimeQuote, cfg: Dict) -> bool:
        """检查基础筛选条件"""
        # 排除ST股票
        if 'ST' in quote.name or '*' in quote.name:
            return False

        # 流通市值（circ_mv单位是元，配置文件单位是亿）
        circ_mv_yi = quote.circ_mv / 100000000 if quote.circ_mv else 0
        if circ_mv_yi < cfg['market_cap']['min'] or circ_mv_yi > cfg['market_cap']['max']:
            return False

        # 换手率
        if quote.turnover_rate < cfg['turnover_rate']['min']:
            return False

        # 量比
        if quote.volume_ratio < cfg['volume_ratio']['min']:
            return False

        # 涨跌幅
        if quote.change_pct < cfg['change_pct']['min'] or quote.change_pct > cfg['change_pct']['max']:
            return False

        return True

    def _phase2_calculate_factors(
        self,
        candidates: List[UnifiedRealtimeQuote],
        include_fundamental: bool,
        include_sentiment: bool,
        max_workers: int
    ) -> List[Dict]:
        """
        Phase 2: 并发因子计算

        Args:
            candidates: 候选股票列表
            include_fundamental: 是否包含基本面
            include_sentiment: 是否包含情绪
            max_workers: 并发线程数

        Returns:
            因子得分列表
        """
        logger.info(f"Phase 2: 并发因子计算（{max_workers}线程）...")

        factor_scores = []

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(
                    self._calculate_single_stock,
                    quote,
                    include_fundamental,
                    include_sentiment
                ): quote for quote in candidates
            }

            for future in as_completed(futures):
                try:
                    result = future.result()
                    if result:
                        factor_scores.append(result)
                except Exception as e:
                    quote = futures[future]
                    logger.warning(f"计算{quote.code}因子失败: {e}")

        return factor_scores

    def _calculate_single_stock(
        self,
        quote: UnifiedRealtimeQuote,
        include_fundamental: bool,
        include_sentiment: bool
    ) -> Optional[Dict]:
        """计算单只股票的因子得分"""
        try:
            # 获取日线数据（返回tuple: (df, source)）
            result = self.fetcher_manager.get_daily_data(quote.code, days=60)
            if result is None:
                return None

            # 解包tuple
            if isinstance(result, tuple):
                df_daily, source = result
            else:
                df_daily = result

            if df_daily is None or len(df_daily) < 20:
                return None

            result = {
                'code': quote.code,
                'name': quote.name,
                'technical_score': 0,
                'fundamental_score': 0,
                'capital_score': 0,
                'sentiment_score': 0,
            }

            # 技术因子（必算）
            result['technical_score'] = self.factor_calculator.calculate_technical_score(
                quote.code, df_daily
            )

            # 基本面因子（可选）
            if include_fundamental:
                result['fundamental_score'] = self.factor_calculator.calculate_fundamental_score(
                    quote.code
                )

            # 资金流因子（必算）
            result['capital_score'] = self.factor_calculator.calculate_capital_score(
                quote.code
            )

            # 情绪因子（可选）
            if include_sentiment:
                result['sentiment_score'] = self.factor_calculator.calculate_sentiment_score(
                    quote.code
                )
            else:
                result['sentiment_score'] = 50  # 中性得分

            return result

        except Exception as e:
            logger.warning(f"计算{quote.code}因子失败: {e}")
            return None

    def _phase3_normalize_and_score(self, factor_scores: List[Dict]) -> List[Dict]:
        """
        Phase 3: 因子标准化与加权评分

        Args:
            factor_scores: 原始因子得分

        Returns:
            标准化后的结果
        """
        logger.info("Phase 3: 因子标准化与加权评分...")

        # 标准化
        normalized = self.normalizer.normalize_factors(factor_scores)

        # 计算综合得分
        results = self.normalizer.calculate_composite_score(normalized)

        return results

    def _get_all_stock_quotes(self) -> List[UnifiedRealtimeQuote]:
        """
        获取全市场A股实时行情（复用OvernightScreener的逻辑）

        Returns:
            实时行情列表
        """
        try:
            # 使用 efinance 的批量实时行情接口
            import efinance as ef

            logger.info("调用 efinance 获取全市场实时行情...")
            df = ef.stock.get_realtime_quotes()

            if df is None or df.empty:
                logger.error("efinance 返回空数据")
                return []

            logger.info(f"efinance 返回 {len(df)} 条数据")

            # 获取列名（在循环外执行一次）
            code_col = '股票代码' if '股票代码' in df.columns else 'code'
            name_col = '股票名称' if '股票名称' in df.columns else 'name'
            price_col = '最新价' if '最新价' in df.columns else 'price'
            pct_col = '涨跌幅' if '涨跌幅' in df.columns else 'pct_chg'
            vol_ratio_col = '量比' if '量比' in df.columns else 'volume_ratio'
            turn_col = '换手率' if '换手率' in df.columns else 'turnover_rate'
            circ_mv_col = '流通市值' if '流通市值' in df.columns else 'circ_mv'

            # 安全转换数值字段，处理 '-' 等无效值
            def safe_float(value, default=0.0):
                """安全转换为浮点数"""
                if value is None or value == '' or value == '-':
                    return default
                try:
                    return float(value)
                except (ValueError, TypeError):
                    return default

            # 转换为 UnifiedRealtimeQuote 对象列表
            quotes = []
            for _, row in df.iterrows():
                try:
                    code = str(row.get(code_col, ''))
                    name = str(row.get(name_col, ''))

                    price = safe_float(row.get(price_col))
                    change_pct = safe_float(row.get(pct_col))
                    volume_ratio = safe_float(row.get(vol_ratio_col))
                    turnover_rate = safe_float(row.get(turn_col))
                    circ_mv = safe_float(row.get(circ_mv_col))

                    # 跳过无效数据
                    if not code or not name or price <= 0:
                        continue

                    from data_provider.realtime_types import UnifiedRealtimeQuote, RealtimeSource
                    quote = UnifiedRealtimeQuote(
                        code=code,
                        name=name,
                        source=RealtimeSource.EFINANCE,
                        price=price,
                        change_pct=change_pct,
                        volume_ratio=volume_ratio,
                        turnover_rate=turnover_rate,
                        circ_mv=circ_mv,
                    )
                    quotes.append(quote)

                except Exception as e:
                    logger.debug(f"解析行情数据失败: {e}")
                    continue

            logger.info(f"成功解析 {len(quotes)} 只股票的行情数据")
            return quotes

        except Exception as e:
            logger.error(f"获取全市场行情失败: {e}")
            return []


def main():
    """命令行入口"""
    import argparse

    parser = argparse.ArgumentParser(description='多因子量化选股')
    parser.add_argument('--quick', action='store_true', help='快速模式（不含基本面）')
    parser.add_argument('--full', action='store_true', help='完整模式（含所有因子）')
    parser.add_argument('--output', type=str, help='输出文件路径')

    args = parser.parse_args()

    # 配置日志
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # 创建选股器
    screener = MultiFactorScreener()

    # 执行选股
    if args.full:
        report = screener.run_screening(include_fundamental=True, include_sentiment=True)
    else:
        report = screener.run_screening(include_fundamental=False, include_sentiment=False)

    # 输出报告
    if args.output:
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(report)
        print(f"报告已保存到: {args.output}")
    else:
        print(report)


if __name__ == '__main__':
    main()
