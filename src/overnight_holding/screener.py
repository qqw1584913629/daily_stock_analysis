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

        # Check time window before screening
        from src.overnight_holding.risk_filter import RiskFilter
        risk_filter = RiskFilter(self.config)
        if not risk_filter.check_time_window():
            logger.error("当前时间不在执行窗口内，建议在 14:30-15:00 之间运行")
            return []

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
        Fetch real-time quotes for all A-share stocks via AkshareFetcher,
        reusing the shared 20-minute _realtime_cache to avoid redundant requests.
        Falls back to Tushare if AkShare fails.

        Returns:
            List of UnifiedRealtimeQuote objects
        """
        from data_provider.realtime_types import UnifiedRealtimeQuote, RealtimeSource
        from data_provider.akshare_fetcher import AkshareFetcher
        from data_provider.tushare_fetcher import TushareFetcher

        # Locate the AkshareFetcher instance held by fetcher_manager
        akshare_fetcher = None
        for f in self.fetcher_manager._fetchers:
            if isinstance(f, AkshareFetcher):
                akshare_fetcher = f
                break

        df = None
        if akshare_fetcher:
            logger.info("尝试使用 AkShare 获取全市场行情...")
            df = akshare_fetcher.get_all_realtime_quotes_df()

        # Fallback to Tushare if AkShare fails
        if df is None or df.empty:
            logger.warning("AkShare 获取失败，尝试使用 Tushare 备用方案...")
            tushare_fetcher = None
            for f in self.fetcher_manager._fetchers:
                if isinstance(f, TushareFetcher):
                    tushare_fetcher = f
                    break

            if tushare_fetcher and tushare_fetcher._api:
                try:
                    import datetime
                    today = datetime.datetime.now().strftime('%Y%m%d')
                    logger.info(f"使用 Tushare 获取 {today} 的市场数据...")

                    # Try daily (basic interface, no special permission required)
                    df = tushare_fetcher._api.daily(trade_date=today)

                    if df is not None and not df.empty:
                        logger.info(f"Tushare 成功获取 {len(df)} 只股票的日线数据")
                        logger.warning("注意: Tushare daily 接口不包含量比、换手率等实时指标，筛选结果可能不准确")
                    else:
                        logger.error("Tushare 返回空数据（可能今天非交易日）")
                except Exception as e:
                    logger.error(f"Tushare 获取失败: {e}")
                    df = None

        if df is None or df.empty:
            logger.error("所有数据源均获取失败，无法继续筛选")
            return []

        logger.info(f"Full-market DataFrame: {len(df)} rows")

        def safe_float(value, default=0.0):
            if value is None or value == '' or value == '-':
                return default
            try:
                return float(value)
            except (ValueError, TypeError):
                return default

        quotes = []
        # Detect data source by column names
        is_tushare = 'ts_code' in df.columns
        is_akshare = '代码' in df.columns

        for _, row in df.iterrows():
            try:
                if is_akshare:
                    # AkShare format
                    code = str(row.get('代码', ''))
                    name = str(row.get('名称', ''))
                    price = safe_float(row.get('最新价'))
                    change_pct = safe_float(row.get('涨跌幅'))
                    volume_ratio = safe_float(row.get('量比'))
                    turnover_rate = safe_float(row.get('换手率'))
                    circ_mv = safe_float(row.get('流通市值'))
                elif is_tushare:
                    # Tushare format: ts_code (e.g., '000001.SZ')
                    ts_code = str(row.get('ts_code', ''))
                    if not ts_code or '.' not in ts_code:
                        continue
                    code = ts_code.split('.')[0]  # Extract '000001' from '000001.SZ'
                    name = ''  # Tushare daily doesn't include name
                    price = safe_float(row.get('close'))
                    # Calculate change_pct from pct_chg if available
                    change_pct = safe_float(row.get('pct_chg', 0.0))
                    # Tushare daily doesn't have volume_ratio and turnover_rate
                    # Use default values to pass initial filter
                    volume_ratio = safe_float(row.get('volume_ratio', 1.0))
                    turnover_rate = safe_float(row.get('turnover_rate', 5.0))
                    circ_mv = safe_float(row.get('circ_mv', 0.0))
                else:
                    logger.warning("Unknown data format, skipping row")
                    continue

                if not code or price <= 0:
                    continue

                if 'ST' in name or 'st' in name:
                    continue

                quote = UnifiedRealtimeQuote(
                    code=code,
                    name=name,
                    source=RealtimeSource.TUSHARE if is_tushare else RealtimeSource.AKSHARE_EM,
                    price=price,
                    change_pct=change_pct,
                    volume_ratio=volume_ratio,
                    turnover_rate=turnover_rate,
                    circ_mv=circ_mv,
                )
                quotes.append(quote)

            except Exception as e:
                logger.debug(f"Failed to parse quote row: {e}")
                continue

        logger.info(f"Parsed {len(quotes)} valid stock quotes")
        return quotes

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
                    'df': df,  # Keep df for risk check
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
        scored_stocks.sort(key=lambda x: x.get('final_score', x.get('score', 0)), reverse=True)

        logger.info(f"评分完成，成功评分 {len(scored_stocks)} 只股票，失败 {failed_count} 只")
        if failed_count > 0:
            logger.warning(f"有 {failed_count} 只股票评分失败（可能是数据获取失败），请使用 --debug 查看详情")

        return scored_stocks

    def score_candidates_enhanced(
        self,
        candidates: List[OvernightCandidate],
        max_workers: int = 10
    ) -> List[Dict[str, Any]]:
        """
        Enhanced scoring with news analysis, risk filtering, fund flow, and sector analysis

        Args:
            candidates: Candidate stock list
            max_workers: Concurrent thread count

        Returns:
            Scored and filtered stock list, sorted by final score
        """
        from src.stock_analyzer import StockTrendAnalyzer
        from src.overnight_holding.risk_filter import RiskFilter
        from src.overnight_holding.news_analyzer import NewsAnalyzer
        from src.overnight_holding.fund_flow_analyzer import FundFlowAnalyzer
        from src.overnight_holding.sector_analyzer import SectorAnalyzer
        from concurrent.futures import ThreadPoolExecutor, as_completed
        from datetime import timedelta

        # Initialize analyzers
        trend_analyzer = StockTrendAnalyzer()
        risk_filter = RiskFilter(self.config)
        news_analyzer = NewsAnalyzer(self.config)
        fund_flow_analyzer = FundFlowAnalyzer(self.fetcher_manager, self.config)
        sector_analyzer = SectorAnalyzer(self.fetcher_manager, self.config)

        # Parse score weights from config
        weights_str = getattr(self.config, 'overnight_score_weights', 'tech:50,news:30,fund:10,sector:10')
        weights = self._parse_score_weights(weights_str)

        logger.info(f"Enhanced scoring enabled with weights: {weights}")

        def score_single_stock(candidate):
            try:
                # Get K-line data
                end_date = datetime.now().strftime('%Y-%m-%d')
                start_date = (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')
                result = self.fetcher_manager.get_daily_data(
                    candidate.code, start_date, end_date
                )

                df = result[0] if isinstance(result, tuple) else result

                if df is None or df.empty:
                    logger.debug(f"Scoring failed {candidate.code}({candidate.name}): No K-line data")
                    return None

                # Inject realtime price
                if candidate.price > 0:
                    df = self._inject_realtime_price(df, candidate.price)

                # 1. Technical analysis score (0-100)
                trend_result = trend_analyzer.analyze(df, candidate.code)
                tech_score = trend_result.signal_score

                # 2. Risk check (filter out high-risk stocks)
                risk_result = risk_filter.check_stock(
                    candidate.code,
                    candidate.name,
                    df,
                    candidate.price,
                    candidate.volume_ratio
                )

                if not risk_result.passed:
                    logger.info(f"[FAIL] Risk filter rejected: {candidate.name}({candidate.code}), "
                                f"factors={risk_result.risk_factors}")
                    return None

                # 3. News sentiment score (0-100)
                news_score = 50.0  # Default neutral
                news_result = None
                if news_analyzer.enabled:
                    news_result = news_analyzer.analyze(candidate.code, candidate.name)
                    if news_result and news_result.search_success:
                        news_score = news_result.sentiment_score

                # 4. Fund flow score (0-100)
                fund_score = 50.0  # Default neutral
                fund_result = None
                if fund_flow_analyzer.enabled:
                    fund_result = fund_flow_analyzer.analyze(candidate.code)
                    if fund_result:
                        fund_score = fund_result.fund_score

                # 5. Sector score (0-100)
                sector_score = 50.0  # Default neutral
                sector_result = None
                if sector_analyzer.enabled:
                    sector_result = sector_analyzer.analyze(candidate.code, candidate.change_pct)
                    if sector_result:
                        sector_score = sector_result.sector_score

                # 6. Calculate weighted final score
                final_score = (
                    tech_score * weights.get('tech', 0.5) +
                    news_score * weights.get('news', 0.3) +
                    fund_score * weights.get('fund', 0.1) +
                    sector_score * weights.get('sector', 0.1)
                )

                return {
                    'code': candidate.code,
                    'name': candidate.name,
                    'final_score': round(final_score, 2),
                    'tech_score': round(tech_score, 2),
                    'news_score': round(news_score, 2),
                    'fund_score': round(fund_score, 2),
                    'sector_score': round(sector_score, 2),
                    'signal': trend_result.buy_signal.value,
                    'trend': trend_result.trend_status.value,
                    'price': candidate.price,
                    'change_pct': candidate.change_pct,
                    'volume_ratio': candidate.volume_ratio,
                    'turnover_rate': candidate.turnover_rate,
                    'ma5': trend_result.ma5,
                    'ma10': trend_result.ma10,
                    'ma20': trend_result.ma20,
                    'bias_ma5': trend_result.bias_ma5,
                    'macd_status': trend_result.macd_status.value,
                    'rsi_status': trend_result.rsi_status.value,
                    'risk_level': risk_result.risk_level,
                    'risk_factors': risk_result.risk_factors,
                    'news_sentiment': news_result.sentiment if news_result else '未分析',
                    'news_count': news_result.news_count if news_result else 0,
                    'news_key_points': news_result.key_points if news_result else [],
                    'news_risk_warnings': news_result.risk_warnings if news_result else [],
                    'fund_main_inflow': fund_result.main_net_inflow if fund_result else 0,
                    'sector_names': sector_result.sectors[:3] if sector_result else [],
                    'sector_rank': sector_result.sector_rank if sector_result else 0,
                }

            except Exception as e:
                logger.debug(f"Enhanced scoring failed {candidate.code}({candidate.name}): {e}")
                return None

        # Concurrent scoring
        logger.info(f"Starting enhanced scoring for {len(candidates)} stocks ({max_workers} threads)...")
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

        # Sort by final score
        scored_stocks.sort(key=lambda x: x['final_score'], reverse=True)

        logger.info(f"Enhanced scoring completed: {len(scored_stocks)} passed, {failed_count} failed/filtered")

        return scored_stocks

    def _parse_score_weights(self, weights_str: str) -> Dict[str, float]:
        """
        Parse score weights from config string

        Args:
            weights_str: Weight string, e.g., "tech:50,news:30,fund:10,sector:10"

        Returns:
            Weight dict with normalized values (sum=1.0)
        """
        weights = {}
        total = 0.0

        try:
            for part in weights_str.split(','):
                key, value = part.strip().split(':')
                weights[key.strip()] = float(value.strip())
                total += weights[key.strip()]

            # Normalize to sum=1.0
            if total > 0:
                for key in weights:
                    weights[key] = weights[key] / total

        except Exception as e:
            logger.warning(f"Failed to parse score weights '{weights_str}': {e}, using defaults")
            weights = {'tech': 0.5, 'news': 0.3, 'fund': 0.1, 'sector': 0.1}

        # Ensure required keys exist with defaults
        if 'tech' not in weights:
            weights['tech'] = 0.5
        if 'news' not in weights:
            weights['news'] = 0.3
        if 'fund' not in weights:
            weights['fund'] = 0.1
        if 'sector' not in weights:
            weights['sector'] = 0.1

        return weights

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

        # Phase 2: 批量评分（使用增强评分）
        max_workers = getattr(self.config, 'market_scan_max_workers', 3)
        scored_stocks = self.score_candidates_enhanced(candidates, max_workers=max_workers)

        # 筛选高分股票
        high_score_stocks = [
            s for s in scored_stocks
            if s['final_score'] >= min_score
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
        avg_score = sum(s.get('final_score', s.get('score', 0)) for s in scored_stocks) / len(scored_stocks)
        strong_buy = len([s for s in scored_stocks if s.get('signal') == '强烈买入'])
        buy = len([s for s in scored_stocks if s.get('signal') == '买入'])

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

            # 使用 final_score 或 score（兼容两种评分方法）
            score = stock.get('final_score', stock.get('score', 0))
            report.append(f"- **综合评分**: {score:.2f} / 100")

            # 如果有分项评分，显示详细信息
            if 'tech_score' in stock:
                report.append(f"  - 技术分析: {stock['tech_score']:.2f}")
            if 'news_score' in stock:
                report.append(f"  - 新闻情绪: {stock['news_score']:.2f}")
            if 'fund_score' in stock:
                report.append(f"  - 资金流向: {stock['fund_score']:.2f}")
            if 'sector_score' in stock:
                report.append(f"  - 板块联动: {stock['sector_score']:.2f}")

            report.append(f"- **买入信号**: {stock.get('signal', 'N/A')}")
            report.append(f"- **趋势状态**: {stock.get('trend', 'N/A')}")
            report.append(f"- **最新价**: {stock.get('price', 0):.2f}")
            report.append(f"- **涨跌幅**: {stock.get('change_pct', 0):.2f}%")
            report.append(f"- **量比**: {stock.get('volume_ratio', 0):.2f}")
            report.append(f"- **换手率**: {stock.get('turnover_rate', 0):.2f}%")
            report.append(f"- **乖离率(MA5)**: {stock.get('bias_ma5', 0):.2f}%")
            report.append(f"- **MACD**: {stock.get('macd_status', 'N/A')}")
            report.append(f"- **RSI**: {stock.get('rsi_status', 'N/A')}")

            # 显示风险信息
            if 'risk_level' in stock:
                report.append(f"- **风险等级**: {stock['risk_level']}")
            if 'risk_factors' in stock and stock['risk_factors']:
                report.append(f"- **风险因素**: {', '.join(stock['risk_factors'])}")

            # 显示新闻信息
            if 'news_sentiment' in stock and stock['news_sentiment'] != '未分析':
                report.append(f"- **新闻情绪**: {stock['news_sentiment']} ({stock.get('news_count', 0)}条)")
            if 'news_key_points' in stock and stock['news_key_points']:
                report.append(f"- **关键要点**: {'; '.join(stock['news_key_points'][:3])}")

            # 显示资金流向
            if 'fund_main_inflow' in stock:
                inflow = stock['fund_main_inflow']
                report.append(f"- **主力资金**: {inflow:.2f}万元")

            # 显示板块信息
            if 'sector_names' in stock and stock['sector_names']:
                report.append(f"- **所属板块**: {', '.join(stock['sector_names'])}")
            if 'sector_rank' in stock and stock['sector_rank'] > 0:
                report.append(f"- **板块排名**: 第{stock['sector_rank']}名")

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
