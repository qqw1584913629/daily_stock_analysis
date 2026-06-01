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
        max_workers: int = 3
    ) -> str:
        """
        执行完整选股流程
        """
        logger.info("=" * 60)
        logger.info("开始多因子量化选股")
        logger.info(f"基本面分析: {'开启' if include_fundamental else '关闭'}")
        logger.info(f"情绪分析: {'开启' if include_sentiment else '关闭'}")
        logger.info("=" * 60)

        candidates = self._phase1_quick_filter()
        if not candidates:
            logger.warning("预筛选后无候选股票")
            return "# 多因子量化选股报告\n\n**无符合条件的股票**"

        logger.info(f"预筛选完成，候选股票: {len(candidates)} 只")

        candidates = self._apply_risk_gate(candidates)
        if not candidates:
            logger.warning("风险门槛过滤后无候选股票")
            return "# 多因子量化选股报告\n\n**无符合条件的股票**"

        logger.info(f"风险门槛过滤后候选股票: {len(candidates)} 只")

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

        regime = self._detect_market_regime()
        weights_override = self.normalizer.get_weights_for_regime(regime)
        normalized = self.normalizer.normalize_factors(factor_scores)
        results = self.normalizer.calculate_composite_score(normalized, weights_override)

        results = [r for r in results if self._passes_final_confirmation(r)]
        if not results:
            logger.warning("最终确认过滤后无候选股票")
            return "# 多因子量化选股报告\n\n**无符合条件的股票**"

        results = sorted(results, key=lambda x: x['composite_score'], reverse=True)
        top_n = self.screening_config['output']['top_n']
        results = results[:top_n]

        logger.info(f"选股完成，TOP {len(results)} 只股票，市场状态={regime or 'default'}")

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

        # 获取全市场行情（通过 DataFetcherManager 统一接口）
        all_quotes = self.fetcher_manager.get_all_realtime_quotes()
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
        if not quote.name:
            return False
        if 'ST' in quote.name.upper() or '*' in quote.name:
            return False

        circ_mv_yi = quote.circ_mv / 100000000 if quote.circ_mv else 0
        if circ_mv_yi < cfg['market_cap']['min'] or circ_mv_yi > cfg['market_cap']['max']:
            return False

        turnover_rate = quote.turnover_rate if quote.turnover_rate is not None else 0
        volume_ratio = quote.volume_ratio if quote.volume_ratio is not None else 0
        change_pct = quote.change_pct if quote.change_pct is not None else 0

        if turnover_rate < cfg['turnover_rate']['min']:
            return False
        if volume_ratio < cfg['volume_ratio']['min']:
            return False
        if change_pct < cfg['change_pct']['min'] or change_pct > cfg['change_pct']['max']:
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
            result = self.fetcher_manager.get_daily_data(quote.code, days=60)
            if result is None:
                return None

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
                'fundamental_score': None,
                'capital_score': 0,
                'sentiment_score': None if not include_sentiment else 0,
            }

            result['technical_score'] = self.factor_calculator.calculate_technical_score(
                quote.code, df_daily
            )

            if include_fundamental:
                result['fundamental_score'] = self.factor_calculator.calculate_fundamental_score(
                    quote.code
                )

            result['capital_score'] = self.factor_calculator.calculate_capital_score(
                quote.code
            )

            if include_sentiment:
                result['sentiment_score'] = self.factor_calculator.calculate_sentiment_score(
                    quote.code
                )

            result['sector_score'] = self._calculate_sector_score(quote)
            result['risk_score'] = self._calculate_risk_score(quote)
            result['regime'] = self._detect_market_regime()
            return result

        except Exception as e:
            logger.warning(f"计算{quote.code}因子失败: {e}")
            return None

    def _apply_risk_gate(self, quotes: List[UnifiedRealtimeQuote]) -> List[UnifiedRealtimeQuote]:
        gate = self.screening_config.get('risk_gate', {})
        if not gate:
            return quotes

        filtered = []
        for quote in quotes:
            if quote.name and ('ST' in quote.name.upper() or '*' in quote.name):
                continue

            change_pct = quote.change_pct if quote.change_pct is not None else 0
            volume_ratio = quote.volume_ratio if quote.volume_ratio is not None else 0
            turnover_rate = quote.turnover_rate if quote.turnover_rate is not None else 0

            if change_pct >= gate.get('max_single_day_change_pct', 9.8):
                continue
            if volume_ratio >= gate.get('max_volume_ratio', 10.0):
                continue
            if turnover_rate > gate.get('max_turnover_rate', 25.0):
                continue

            filtered.append(quote)

        return filtered

    def _passes_final_confirmation(self, row: Dict) -> bool:
        final_filter = self.screening_config.get('final_filter', {})
        if row.get('risk_score', 0) < final_filter.get('min_risk_score', 40):
            return False
        if row.get('sector_score', 0) < final_filter.get('min_sector_score', 50):
            return False
        if row.get('capital_score', 0) < final_filter.get('min_capital_score', 5):
            return False
        return True

    def _calculate_sector_score(self, quote: UnifiedRealtimeQuote) -> float:
        change_pct = quote.change_pct if quote.change_pct is not None else 0
        volume_ratio = quote.volume_ratio if quote.volume_ratio is not None else 0
        turnover_rate = quote.turnover_rate if quote.turnover_rate is not None else 0

        score = 50.0
        if 0.5 <= change_pct <= 5:
            score += 15
        elif change_pct > 7:
            score -= 10
        if 1.2 <= volume_ratio <= 4:
            score += 15
        elif volume_ratio > 8:
            score -= 10
        if 3 <= turnover_rate <= 12:
            score += 15
        elif turnover_rate > 20:
            score -= 10
        return max(0.0, min(100.0, score))

    def _calculate_risk_score(self, quote: UnifiedRealtimeQuote) -> float:
        change_pct = quote.change_pct if quote.change_pct is not None else 0
        volume_ratio = quote.volume_ratio if quote.volume_ratio is not None else 0
        turnover_rate = quote.turnover_rate if quote.turnover_rate is not None else 0

        score = 100.0
        if change_pct >= 7:
            score -= 30
        elif change_pct <= -1:
            score -= 10
        if volume_ratio >= 8:
            score -= 25
        elif volume_ratio < 0.8:
            score -= 10
        if turnover_rate >= 15:
            score -= 20
        elif turnover_rate < 2:
            score -= 10
        return max(0.0, score)

    def _detect_market_regime(self) -> str:
        try:
            return getattr(self.config, 'market_regime', None) or 'range'
        except Exception:
            return 'range'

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
