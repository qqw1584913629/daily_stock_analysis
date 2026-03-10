# -*- coding: utf-8 -*-
"""
===================================
一夜持股法筛选器 - 核心逻辑
===================================

实现八步筛选法，从全市场5000只股票中筛选出符合条件的强势股
"""

import logging
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from datetime import datetime
import pandas as pd

from data_provider.base import DataFetcherManager
from data_provider.realtime_types import UnifiedRealtimeQuote
from src.config import get_config

logger = logging.getLogger(__name__)


@dataclass
class OvernightCandidate:
    """一夜持股法候选股票"""
    code: str
    name: str
    price: float
    change_pct: float
    volume_ratio: float
    turnover_rate: float
    circ_mv: float  # 流通市值（亿）

    # 筛选步骤通过情况
    passed_steps: List[int]

    # 评分（0-100）
    score: float = 0.0

    # 详细信息
    details: Dict[str, Any] = None

    def __post_init__(self):
        if self.details is None:
            self.details = {}

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'code': self.code,
            'name': self.name,
            'price': self.price,
            'change_pct': self.change_pct,
            'volume_ratio': self.volume_ratio,
            'turnover_rate': self.turnover_rate,
            'circ_mv': self.circ_mv,
            'passed_steps': self.passed_steps,
            'score': self.score,
            'details': self.details,
        }


class OvernightScreener:
    """
    一夜持股法筛选器

    核心功能：
    1. 获取全市场A股列表
    2. 执行八步筛选
    3. 生成选股报告
    """

    def __init__(self, config=None):
        """
        初始化筛选器

        Args:
            config: 配置对象，如果为None则使用默认配置
        """
        self.config = config or get_config()
        self.fetcher_manager = DataFetcherManager()

        # 从配置读取筛选参数
        self.gain_min = getattr(self.config, 'overnight_gain_min', 3.0)
        self.gain_max = getattr(self.config, 'overnight_gain_max', 5.0)
        self.volume_ratio_min = getattr(self.config, 'overnight_volume_ratio_min', 1.0)
        self.turnover_min = getattr(self.config, 'overnight_turnover_min', 5.0)
        self.turnover_max = getattr(self.config, 'overnight_turnover_max', 10.0)
        self.mv_min = getattr(self.config, 'overnight_mv_min', 50.0)
        self.mv_max = getattr(self.config, 'overnight_mv_max', 200.0)

        logger.info(f"一夜持股法筛选器初始化完成")
        logger.info(f"筛选参数: 涨幅[{self.gain_min}%-{self.gain_max}%], "
                   f"量比>={self.volume_ratio_min}, "
                   f"换手率[{self.turnover_min}%-{self.turnover_max}%], "
                   f"市值[{self.mv_min}-{self.mv_max}亿]")

    def screen_stocks(self, timestamp: str = None) -> List[OvernightCandidate]:
        """
        执行完整的八步筛选

        Args:
            timestamp: 筛选时间点，格式 "HH:MM"，默认为当前时间

        Returns:
            符合条件的候选股票列表
        """
        if timestamp is None:
            timestamp = datetime.now().strftime("%H:%M")

        logger.info(f"=" * 60)
        logger.info(f"开始执行一夜持股法筛选 - {timestamp}")
        logger.info(f"=" * 60)

        # Phase 1: 步骤1-4（快速筛选）
        logger.info("\n【Phase 1】步骤1-4：快速筛选（涨幅、量比、换手率、市值）")
        candidates = self._phase1_quick_filter()

        if not candidates:
            logger.warning("Phase 1 筛选后无候选股票")
            return []

        logger.info(f"Phase 1 完成，候选股票数量: {len(candidates)}")

        # TODO: Phase 2: 步骤5-6（K线分析）
        # TODO: Phase 3: 步骤7-8（分时图分析）

        return candidates

    def _phase1_quick_filter(self) -> List[OvernightCandidate]:
        """
        Phase 1: 快速筛选（步骤1-4）

        从全市场获取实时行情，按涨幅、量比、换手率、市值筛选

        Returns:
            通过步骤1-4的候选股票列表
        """
        # 步骤0: 获取全市场实时行情
        logger.info("步骤0: 获取全市场A股实时行情...")
        all_quotes = self._get_all_stock_quotes()

        if not all_quotes:
            logger.error("获取全市场行情失败")
            return []

        logger.info(f"获取到 {len(all_quotes)} 只股票的实时行情")

        # 步骤1: 涨幅筛选（3%-5%）
        logger.info(f"\n步骤1: 涨幅筛选 [{self.gain_min}% - {self.gain_max}%]")
        step1_passed = self._step1_filter_by_gain(all_quotes)
        logger.info(f"  通过数量: {len(step1_passed)} / {len(all_quotes)}")

        if not step1_passed:
            return []

        # 步骤2: 量比筛选（>1）
        logger.info(f"\n步骤2: 量比筛选 [>= {self.volume_ratio_min}]")
        step2_passed = self._step2_filter_by_volume_ratio(step1_passed)
        logger.info(f"  通过数量: {len(step2_passed)} / {len(step1_passed)}")

        if not step2_passed:
            return []

        # 步骤3: 换手率筛选（5%-10%）
        logger.info(f"\n步骤3: 换手率筛选 [{self.turnover_min}% - {self.turnover_max}%]")
        step3_passed = self._step3_filter_by_turnover(step2_passed)
        logger.info(f"  通过数量: {len(step3_passed)} / {len(step2_passed)}")

        if not step3_passed:
            return []

        # 步骤4: 市值筛选（50亿-200亿）
        logger.info(f"\n步骤4: 市值筛选 [{self.mv_min}亿 - {self.mv_max}亿]")
        step4_passed = self._step4_filter_by_market_cap(step3_passed)
        logger.info(f"  通过数量: {len(step4_passed)} / {len(step3_passed)}")

        return step4_passed

    def _get_all_stock_quotes(self) -> List[UnifiedRealtimeQuote]:
        """
        获取全市场A股实时行情

        使用 efinance 的批量接口，一次性获取所有股票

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

                    # 跳过ST股票
                    if 'ST' in name or 'st' in name:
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

    def _step1_filter_by_gain(self, quotes: List[UnifiedRealtimeQuote]) -> List[UnifiedRealtimeQuote]:
        """
        步骤1: 涨幅筛选

        筛选条件：涨幅在 [gain_min, gain_max] 区间内

        Args:
            quotes: 实时行情列表

        Returns:
            通过筛选的行情列表
        """
        return [q for q in quotes if self.gain_min <= q.change_pct <= self.gain_max]

    def _step2_filter_by_volume_ratio(self, quotes: List[UnifiedRealtimeQuote]) -> List[UnifiedRealtimeQuote]:
        """
        步骤2: 量比筛选

        筛选条件：量比 >= volume_ratio_min
        剔除冷门股

        Args:
            quotes: 实时行情列表

        Returns:
            通过筛选的行情列表
        """
        return [q for q in quotes if q.volume_ratio >= self.volume_ratio_min]

    def _step3_filter_by_turnover(self, quotes: List[UnifiedRealtimeQuote]) -> List[UnifiedRealtimeQuote]:
        """
        步骤3: 换手率筛选

        筛选条件：换手率在 [turnover_min, turnover_max] 区间内
        流动性适中

        Args:
            quotes: 实时行情列表

        Returns:
            通过筛选的行情列表
        """
        return [q for q in quotes if self.turnover_min <= q.turnover_rate <= self.turnover_max]

    def _step4_filter_by_market_cap(self, quotes: List[UnifiedRealtimeQuote]) -> List[OvernightCandidate]:
        """
        步骤4: 市值筛选

        筛选条件：流通市值在 [mv_min, mv_max] 区间内（单位：亿）
        避免小盘股和大盘股

        Args:
            quotes: 实时行情列表

        Returns:
            通过筛选的候选股票列表（转换为 OvernightCandidate 对象）
        """
        candidates = []
        for quote in quotes:
            # 流通市值（单位：亿）
            circ_mv_yi = quote.circ_mv / 1e8 if quote.circ_mv > 0 else 0

            if self.mv_min <= circ_mv_yi <= self.mv_max:
                # 转换为候选股票对象
                candidate = OvernightCandidate(
                    code=quote.code,
                    name=quote.name,
                    price=quote.price,
                    change_pct=quote.change_pct,
                    volume_ratio=quote.volume_ratio,
                    turnover_rate=quote.turnover_rate,
                    circ_mv=circ_mv_yi,
                    passed_steps=[1, 2, 3, 4],  # 通过了步骤1-4
                    score=self._calculate_score(quote, circ_mv_yi),
                )
                candidates.append(candidate)

        # 按评分排序
        candidates.sort(key=lambda x: x.score, reverse=True)

        return candidates

    def _calculate_score(self, quote: UnifiedRealtimeQuote, circ_mv_yi: float) -> float:
        """
        计算候选股票的评分（0-100）

        评分维度：
        1. 涨幅适中性（30分）：越接近4%越好
        2. 量比强度（25分）：量比越大越好，但不超过5
        3. 换手率适中性（25分）：越接近7.5%越好
        4. 市值适中性（20分）：越接近100亿越好

        Args:
            quote: 实时行情
            circ_mv_yi: 流通市值（亿）

        Returns:
            评分（0-100）
        """
        score = 0.0

        # 1. 涨幅适中性（30分）：越接近4%越好
        target_gain = 4.0
        gain_deviation = abs(quote.change_pct - target_gain)
        gain_score = max(0, 30 - gain_deviation * 15)  # 偏离1%扣15分
        score += gain_score

        # 2. 量比强度（25分）：量比越大越好，但不超过5
        volume_ratio_capped = min(quote.volume_ratio, 5.0)
        volume_score = (volume_ratio_capped / 5.0) * 25
        score += volume_score

        # 3. 换手率适中性（25分）：越接近7.5%越好
        target_turnover = 7.5
        turnover_deviation = abs(quote.turnover_rate - target_turnover)
        turnover_score = max(0, 25 - turnover_deviation * 10)  # 偏离1%扣10分
        score += turnover_score

        # 4. 市值适中性（20分）：越接近100亿越好
        target_mv = 100.0
        mv_deviation = abs(circ_mv_yi - target_mv)
        mv_score = max(0, 20 - mv_deviation / 10)  # 偏离10亿扣1分
        score += mv_score

        return round(score, 2)

    def _inject_realtime_price(self, df: pd.DataFrame, realtime_price: float) -> pd.DataFrame:
        """
        将实时价格注入到历史K线数据中

        Args:
            df: 历史K线数据
            realtime_price: 实时价格（来自Phase 1的实时行情）

        Returns:
            注入实时价格后的DataFrame
        """
        if df is None or df.empty or realtime_price <= 0:
            return df

        df = df.copy()

        # 获取最后一行索引
        idx = df.index[-1]

        # 更新最后一根K线的收盘价为实时价格
        df.loc[idx, 'close'] = realtime_price

        # 如果实时价格高于最高价，更新最高价
        if realtime_price > df.loc[idx, 'high']:
            df.loc[idx, 'high'] = realtime_price

        # 如果实时价格低于最低价，更新最低价
        if realtime_price < df.loc[idx, 'low']:
            df.loc[idx, 'low'] = realtime_price

        logger.debug(f"注入实时价格: {realtime_price:.2f}元")

        return df

    def score_candidates(
        self,
        candidates: List[OvernightCandidate],
        max_workers: int = 10
    ) -> List[Dict[str, Any]]:
        """
        批量评分候选股票

        Args:
            candidates: 候选股票列表
            max_workers: 并发线程数

        Returns:
            评分结果列表，按评分降序排序
        """
        from src.stock_analyzer import StockTrendAnalyzer
        from concurrent.futures import ThreadPoolExecutor, as_completed
        from datetime import timedelta

        analyzer = StockTrendAnalyzer()

        def score_single_stock(candidate):
            try:
                # 获取60日K线数据
                end_date = datetime.now().strftime('%Y-%m-%d')
                start_date = (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')
                result = self.fetcher_manager.get_daily_data(
                    candidate.code, start_date, end_date
                )

                # get_daily_data 返回 (df, source) 元组
                df = result[0] if isinstance(result, tuple) else result

                if df is None or df.empty:
                    logger.debug(f"评分失败 {candidate.code}({candidate.name}): 无法获取K线数据")
                    return None

                # 【新增】注入实时价格（与个股分析保持一致）
                if candidate.price > 0:
                    df = self._inject_realtime_price(df, candidate.price)

                # 趋势分析和评分
                result = analyzer.analyze(df, candidate.code)

                return {
                    'code': candidate.code,
                    'name': candidate.name,
                    'score': result.signal_score,
                    'signal': result.buy_signal.value,
                    'trend': result.trend_status.value,
                    'price': candidate.price,
                    'change_pct': candidate.change_pct,
                    'volume_ratio': candidate.volume_ratio,
                    'turnover_rate': candidate.turnover_rate,
                    'ma5': result.ma5,
                    'ma10': result.ma10,
                    'ma20': result.ma20,
                    'bias_ma5': result.bias_ma5,
                    'macd_status': result.macd_status.value,
                    'rsi_status': result.rsi_status.value,
                }
            except Exception as e:
                logger.debug(f"评分失败 {candidate.code}({candidate.name}): {e}")
                return None

        # 并发评分
        logger.info(f"开始批量评分 {len(candidates)} 只股票（{max_workers}线程并发）...")
        scored_stocks = []
        failed_count = 0

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(score_single_stock, c): c
                for c in candidates
            }

            for future in as_completed(futures):
                result = future.result()
                if result is not None:
                    scored_stocks.append(result)
                else:
                    failed_count += 1

        # 按评分排序
        scored_stocks.sort(key=lambda x: x['score'], reverse=True)

        logger.info(f"评分完成，成功评分 {len(scored_stocks)} 只股票，失败 {failed_count} 只")
        if failed_count > 0:
            logger.warning(f"有 {failed_count} 只股票评分失败（可能是数据获取失败），请使用 --debug 查看详情")

        return scored_stocks

    def scan_and_score_market(
        self,
        min_score: float = 60.0,
        top_n: int = 50,
        use_phase1_filter: bool = True
    ) -> List[Dict[str, Any]]:
        """
        全市场扫描和评分

        Args:
            min_score: 最低评分阈值
            top_n: 返回前N只股票
            use_phase1_filter: 是否使用Phase 1快速筛选

        Returns:
            高分股票列表
        """
        logger.info("=" * 60)
        logger.info("开始全市场股票扫描和评分")
        logger.info("=" * 60)

        # Phase 1: 快速筛选（可选）
        if use_phase1_filter:
            candidates = self._phase1_quick_filter()
            logger.info(f"Phase 1 筛选完成：{len(candidates)} 只候选股票")
        else:
            # 不筛选，直接获取全市场
            all_quotes = self._get_all_stock_quotes()
            candidates = [
                OvernightCandidate(
                    code=q.code,
                    name=q.name,
                    price=q.price,
                    change_pct=q.change_pct,
                    volume_ratio=q.volume_ratio,
                    turnover_rate=q.turnover_rate,
                    circ_mv=q.circ_mv / 1e8,
                    passed_steps=[],
                )
                for q in all_quotes
            ]
            logger.info(f"获取全市场股票：{len(candidates)} 只")

        if not candidates:
            logger.warning("无候选股票可评分")
            return []

        # Phase 2: 批量评分
        max_workers = getattr(self.config, 'market_scan_max_workers', 10)
        scored_stocks = self.score_candidates(candidates, max_workers=max_workers)

        # 筛选高分股票
        high_score_stocks = [
            s for s in scored_stocks
            if s['score'] >= min_score
        ]

        logger.info(f"高分股票（>={min_score}分）：{len(high_score_stocks)} 只")

        # 返回前N只
        return high_score_stocks[:top_n]

    def generate_market_scan_report(
        self,
        scored_stocks: List[Dict[str, Any]]
    ) -> str:
        """
        生成全市场扫描报告

        Args:
            scored_stocks: 评分结果列表

        Returns:
            Markdown格式的报告
        """
        if not scored_stocks:
            return "# 全市场股票扫描报告\n\n暂无符合条件的高分股票。"

        report = []
        report.append("# 全市场股票扫描报告")
        report.append("")
        report.append(f"**扫描时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        report.append(f"**高分股票数量**: {len(scored_stocks)}")
        report.append("")
        report.append("---")
        report.append("")

        # 统计信息
        avg_score = sum(s['score'] for s in scored_stocks) / len(scored_stocks)
        strong_buy = len([s for s in scored_stocks if s['signal'] == '强烈买入'])
        buy = len([s for s in scored_stocks if s['signal'] == '买入'])

        report.append("## 统计信息")
        report.append("")
        report.append(f"- 平均评分: {avg_score:.2f}")
        report.append(f"- 强烈买入: {strong_buy} 只")
        report.append(f"- 买入: {buy} 只")
        report.append("")
        report.append("---")
        report.append("")

        # 高分股票列表
        report.append("## 高分股票 TOP 20")
        report.append("")

        for i, stock in enumerate(scored_stocks[:20], 1):
            # 信号emoji
            signal_emoji = {
                '强烈买入': '🔥🔥🔥',
                '买入': '🔥🔥',
                '持有': '🔥',
                '观望': '⚠️',
                '卖出': '❌'
            }.get(stock['signal'], '')

            report.append(f"### {i}. {stock['name']} ({stock['code']}) {signal_emoji}")
            report.append("")
            report.append(f"- **综合评分**: {stock['score']:.2f} / 100")
            report.append(f"- **买入信号**: {stock['signal']}")
            report.append(f"- **趋势状态**: {stock['trend']}")
            report.append(f"- **最新价**: {stock['price']:.2f}")
            report.append(f"- **涨跌幅**: {stock['change_pct']:.2f}%")
            report.append(f"- **量比**: {stock['volume_ratio']:.2f}")
            report.append(f"- **换手率**: {stock['turnover_rate']:.2f}%")
            report.append(f"- **乖离率(MA5)**: {stock['bias_ma5']:.2f}%")
            report.append(f"- **MACD**: {stock['macd_status']}")
            report.append(f"- **RSI**: {stock['rsi_status']}")
            report.append("")

        if len(scored_stocks) > 20:
            report.append(f"*（仅显示前20只，共{len(scored_stocks)}只）*")
            report.append("")

        report.append("---")
        report.append("")
        report.append("## 使用建议")
        report.append("")
        report.append("- **强烈买入（🔥🔥🔥）**: 评分>=75分，多头排列，可重点关注")
        report.append("- **买入（🔥🔥）**: 评分>=60分，趋势向好，可适当配置")
        report.append("- **持有（🔥）**: 评分>=45分，观察为主")
        report.append("- **风险提示**: 本报告仅供参考，不构成投资建议")
        report.append("")

        return "\n".join(report)

    def generate_report(self, candidates: List[OvernightCandidate]) -> str:
        """
        生成选股报告（Markdown格式）

        Args:
            candidates: 候选股票列表

        Returns:
            Markdown格式的报告
        """
        if not candidates:
            return "# 一夜持股法选股报告\n\n**筛选时间**: {}\n\n暂无符合条件的股票。".format(
                datetime.now().strftime("%Y-%m-%d %H:%M")
            )

        report = []
        report.append("# 一夜持股法选股报告")
        report.append("")
        report.append(f"**筛选时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        report.append(f"**候选股票数量**: {len(candidates)}")
        report.append("")
        report.append("---")
        report.append("")

        # 筛选参数
        report.append("## 筛选参数")
        report.append("")
        report.append(f"- 涨幅: {self.gain_min}% - {self.gain_max}%")
        report.append(f"- 量比: >= {self.volume_ratio_min}")
        report.append(f"- 换手率: {self.turnover_min}% - {self.turnover_max}%")
        report.append(f"- 流通市值: {self.mv_min}亿 - {self.mv_max}亿")
        report.append("")
        report.append("---")
        report.append("")

        # 候选股票列表
        report.append("## 候选股票")
        report.append("")

        for i, candidate in enumerate(candidates[:20], 1):  # 最多显示前20只
            report.append(f"### {i}. {candidate.name} ({candidate.code})")
            report.append("")
            report.append(f"- **评分**: {candidate.score:.2f} / 100")
            report.append(f"- **最新价**: {candidate.price:.2f}")
            report.append(f"- **涨幅**: {candidate.change_pct:.2f}%")
            report.append(f"- **量比**: {candidate.volume_ratio:.2f}")
            report.append(f"- **换手率**: {candidate.turnover_rate:.2f}%")
            report.append(f"- **流通市值**: {candidate.circ_mv:.2f}亿")
            report.append(f"- **通过步骤**: {', '.join(map(str, candidate.passed_steps))}")
            report.append("")

        if len(candidates) > 20:
            report.append(f"*（仅显示前20只，共{len(candidates)}只）*")
            report.append("")

        report.append("---")
        report.append("")
        report.append("## 操作建议")
        report.append("")
        report.append("- **买入时机**: 14:50 左右建仓")
        report.append("- **止损**: 次日开盘价 < 买入价 -3%")
        report.append("- **止盈**: 次日开盘价 > 买入价 +2%")
        report.append("- **持仓时间**: 最长1个交易日")
        report.append("")

        return "\n".join(report)


if __name__ == "__main__":
    # 测试代码
    import sys
    import os

    # 使用相对路径
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

    from src.logging_config import setup_logging
    setup_logging(log_prefix="overnight_test", debug=True)

    screener = OvernightScreener()
    candidates = screener.screen_stocks()

    print("\n" + "=" * 60)
    print(f"筛选完成，找到 {len(candidates)} 只候选股票")
    print("=" * 60)

    if candidates:
        print("\n前10只候选股票：")
        for i, c in enumerate(candidates[:10], 1):
            print(f"{i}. {c.name}({c.code}): 评分={c.score:.2f}, "
                  f"涨幅={c.change_pct:.2f}%, 量比={c.volume_ratio:.2f}, "
                  f"换手率={c.turnover_rate:.2f}%, 市值={c.circ_mv:.2f}亿")

        # 生成报告
        report = screener.generate_report(candidates)
        print("\n" + "=" * 60)
        print("选股报告：")
        print("=" * 60)
        print(report)
