# -*- coding: utf-8 -*-
"""
===================================
金叉死叉法全市场筛选器
===================================

实现基于均线金叉/死叉的技术分析筛选策略：
- **金叉**：短期均线（如 MA5）从下向上穿越长期均线（如 MA10/MA20），买入信号
- **死叉**：短期均线从上向下穿越长期均线，卖出信号

核心功能：
1. 获取全市场实时行情
2. 检测金叉/死叉信号（最近 N 日内）
3. 技术面评分和排序
4. 生成选股报告并推送
"""

import logging
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import pandas as pd

from data_provider.base import DataFetcherManager
from data_provider.realtime_types import UnifiedRealtimeQuote
from src.config import get_config, Config
from src.stock_analyzer import StockTrendAnalyzer, TrendAnalysisResult

logger = logging.getLogger(__name__)


@dataclass
class GoldenCrossSignal:
    """金叉/死叉信号"""
    code: str
    name: str
    signal_type: str  # "golden_cross" / "death_cross"
    cross_days_ago: int  # 金叉/死叉发生在 N 天前
    ma_short: int  # 短期均线周期（如 5）
    ma_long: int  # 长期均线周期（如 10/20）
    price: float
    change_pct: float
    volume_ratio: float
    trend_status: str  # 多头/空头排列
    bias_ma5: float  # 乖离率
    macd_status: str  # MACD 状态
    score: float = 0.0  # 信号强度评分

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'code': self.code,
            'name': self.name,
            'signal_type': self.signal_type,
            'cross_days_ago': self.cross_days_ago,
            'ma_short': self.ma_short,
            'ma_long': self.ma_long,
            'price': self.price,
            'change_pct': self.change_pct,
            'volume_ratio': self.volume_ratio,
            'trend_status': self.trend_status,
            'bias_ma5': self.bias_ma5,
            'macd_status': self.macd_status,
            'score': self.score,
        }


class GoldenCrossScreener:
    """
    金叉死叉法筛选器

    核心功能：
    1. 获取全市场 A 股列表
    2. 执行金叉/死叉检测
    3. 生成选股报告
    """

    def __init__(self, config: Optional[Config] = None):
        """
        初始化筛选器

        Args:
            config: 配置对象，如果为 None 则使用默认配置
        """
        self.config = config or get_config()
        self.fetcher_manager = DataFetcherManager()

        # 从配置读取筛选参数
        self.ma_short = getattr(self.config, 'golden_cross_ma_short', 5)
        self.ma_long = getattr(self.config, 'golden_cross_ma_long', 10)
        self.lookback_days = getattr(self.config, 'golden_cross_lookback_days', 20)  # 改为 20 天，增加检测范围
        self.bias_threshold = getattr(self.config, 'golden_cross_bias_threshold', 5.0)
        self.min_score = getattr(self.config, 'golden_cross_min_score', 60.0)
        self.top_n = getattr(self.config, 'golden_cross_top_n', 50)
        self.max_workers = getattr(self.config, 'golden_cross_max_workers', 10)

        logger.info(f"金叉死叉筛选器初始化完成")
        logger.info(f"筛选参数：MA{self.ma_short}/{self.ma_long}, "
                   f"检测窗口={self.lookback_days}日，乖离率阈值={self.bias_threshold}%")

    def scan_market(self, symbol_list: Optional[List[str]] = None) -> List[GoldenCrossSignal]:
        """
        扫描全市场，检测金叉/死叉信号

        Args:
            symbol_list: 指定股票列表，如果为 None 则扫描全市场

        Returns:
            检测到的金叉/死叉信号列表
        """
        logger.info("=" * 60)
        logger.info("开始执行金叉死叉法全市场扫描")
        logger.info(f"参数：MA{self.ma_short}/{self.ma_long}, 检测窗口={self.lookback_days}日")
        logger.info("=" * 60)

        # Step 1: 获取全市场实时行情
        logger.info("\nStep 1: 获取全市场实时行情...")
        all_quotes = self._get_all_stock_quotes()

        if not all_quotes:
            logger.error("获取全市场行情失败")
            return []

        logger.info(f"获取到 {len(all_quotes)} 只股票的实时行情")

        # Step 2: 检测金叉/死叉信号
        logger.info(f"\nStep 2: 执行金叉/死叉检测（{self.lookback_days}日内）...")
        signals = self._detect_cross_signals(all_quotes)

        logger.info(f"检测到 {len(signals)} 个金叉/死叉信号")

        if not signals:
            logger.warning("未检测到符合条件的金叉/死叉信号")
            return []

        # Step 3: 评分和排序
        logger.info("\nStep 3: 信号评分和排序...")
        scored_signals = self._score_signals(signals)

        # 按评分降序排序
        scored_signals.sort(key=lambda x: x.score, reverse=True)

        logger.info(f"评分完成，最高评分：{scored_signals[0].score:.2f}")

        return scored_signals

    def _get_all_stock_quotes(self) -> List[UnifiedRealtimeQuote]:
        """
        获取全市场 A 股实时行情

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
                        logger.warning("注意：Tushare daily 接口不包含量比、换手率等实时指标，筛选结果可能不准确")
                    else:
                        logger.error("Tushare 返回空数据（可能今天非交易日）")
                except Exception as e:
                    logger.error(f"Tushare 获取失败：{e}")
                    df = None

        if df is None or df.empty:
            logger.error("所有数据源均获取失败，无法继续筛选")
            return []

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
                elif is_tushare:
                    # Tushare format: ts_code (e.g., '000001.SZ')
                    ts_code = str(row.get('ts_code', ''))
                    if not ts_code or '.' not in ts_code:
                        continue
                    code = ts_code.split('.')[0]  # Extract '000001' from '000001.SZ'
                    name = ''  # Tushare daily doesn't include name
                    price = safe_float(row.get('close'))
                    change_pct = safe_float(row.get('pct_chg', 0.0))
                    volume_ratio = safe_float(row.get('volume_ratio', 1.0))
                else:
                    logger.warning("Unknown data format, skipping row")
                    continue

                if not code or price <= 0:
                    continue

                # Skip ST stocks
                if 'ST' in name or 'st' in name:
                    continue

                quote = UnifiedRealtimeQuote(
                    code=code,
                    name=name,
                    source=RealtimeSource.TUSHARE if is_tushare else RealtimeSource.AKSHARE_EM,
                    price=price,
                    change_pct=change_pct,
                    volume_ratio=volume_ratio,
                )
                quotes.append(quote)

            except Exception as e:
                logger.debug(f"Failed to parse quote row: {e}")
                continue

        logger.info(f"Parsed {len(quotes)} valid stock quotes")
        return quotes

    def _detect_cross_signals(
        self,
        quotes: List[UnifiedRealtimeQuote],
        max_workers: Optional[int] = None
    ) -> List[GoldenCrossSignal]:
        """
        检测金叉/死叉信号

        Args:
            quotes: 实时行情列表
            max_workers: 并发线程数

        Returns:
            检测到的信号列表
        """
        from concurrent.futures import ThreadPoolExecutor, as_completed

        workers = max_workers or self.max_workers
        signals = []
        failed_count = 0

        def detect_single_stock(quote: UnifiedRealtimeQuote) -> Optional[GoldenCrossSignal]:
            """检测单只股票的金叉/死叉信号"""
            try:
                from datetime import timedelta, datetime

                # 获取 K 线数据（需要足够的天数用于均线计算）
                end_date = datetime.now().strftime('%Y-%m-%d')
                start_date = (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')
                result = self.fetcher_manager.get_daily_data(
                    quote.code,
                    start_date,
                    end_date
                )

                # get_daily_data 返回 (df, source) 元组
                klines = result[0] if isinstance(result, tuple) else result

                if klines is None or klines.empty or len(klines) < self.ma_long + 10:
                    logger.debug(f"{quote.code} 数据不足 (rows={len(klines) if klines is not None else 0})，跳过")
                    return None

                # 计算均线
                df = klines.copy()
                df[f'MA{self.ma_short}'] = df['close'].rolling(window=self.ma_short).mean()
                df[f'MA{self.ma_long}'] = df['close'].rolling(window=self.ma_long).mean()

                # 检测金叉/死叉
                cross_signal = self._find_cross_in_window(
                    df,
                    ma_short_col=f'MA{self.ma_short}',
                    ma_long_col=f'MA{self.ma_long}',
                    lookback_days=self.lookback_days
                )

                if cross_signal is None:
                    logger.debug(f"{quote.code} 未检测到金叉/死叉信号")
                    return None

                cross_type, cross_days_ago = cross_signal

                # 计算其他指标
                df = self._calculate_indicators(df)
                latest = df.iloc[-1]

                # 乖离率检查（不追高）
                bias_ma5 = latest.get('bias_ma5', 0)
                if bias_ma5 is None or pd.isna(bias_ma5):
                    bias_ma5 = 0.0
                if abs(bias_ma5) > self.bias_threshold:
                    logger.debug(f"{quote.code} 乖离率 {bias_ma5:.2f}% 超出阈值 {self.bias_threshold}%，跳过")
                    return None

                # 获取趋势分析结果
                trend_analyzer = StockTrendAnalyzer()
                trend_result = trend_analyzer.analyze(df, quote.code)

                signal = GoldenCrossSignal(
                    code=quote.code,
                    name=quote.name,
                    signal_type=cross_type,
                    cross_days_ago=cross_days_ago,
                    ma_short=self.ma_short,
                    ma_long=self.ma_long,
                    price=quote.price,
                    change_pct=quote.change_pct,
                    volume_ratio=quote.volume_ratio,
                    trend_status=trend_result.trend_status.value,
                    bias_ma5=bias_ma5,
                    macd_status=trend_result.macd_status.value,
                )

                return signal

            except Exception as e:
                logger.debug(f"检测失败 {quote.code}: {e}")
                return None

        # 并发检测
        logger.info(f"开始并发检测 {len(quotes)} 只股票（{workers}线程并发）...")
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(detect_single_stock, q): q
                for q in quotes
            }

            for future in as_completed(futures):
                result = future.result()
                if result is not None:
                    signals.append(result)
                else:
                    failed_count += 1

        logger.info(f"信号检测完成，检测到 {len(signals)} 个信号，失败/跳过 {failed_count} 只")

        return signals

    def _find_cross_in_window(
        self,
        df: pd.DataFrame,
        ma_short_col: str,
        ma_long_col: str,
        lookback_days: int
    ) -> Optional[Tuple[str, int]]:
        """
        在指定窗口内查找金叉/死叉信号

        Args:
            df: 包含均线数据的 DataFrame
            ma_short_col: 短期均线列名
            ma_long_col: 长期均线列名
            lookback_days: 回溯天数

        Returns:
            (cross_type, days_ago) 或 None
            cross_type: "golden_cross" 或 "death_cross"
            days_ago: 信号发生在 N 天前
        """
        if len(df) < lookback_days + 2:
            return None

        # 获取最近 N 日的数据
        recent_df = df.tail(lookback_days + 1)

        for i in range(1, len(recent_df)):
            prev_row = recent_df.iloc[i - 1]
            curr_row = recent_df.iloc[i]

            prev_short = prev_row[ma_short_col]
            prev_long = prev_row[ma_long_col]
            curr_short = curr_row[ma_short_col]
            curr_long = curr_row[ma_long_col]

            if pd.isna(prev_short) or pd.isna(prev_long) or pd.isna(curr_short) or pd.isna(curr_long):
                continue

            # 金叉检测：短期均线上穿长期均线
            if prev_short <= prev_long and curr_short > curr_long:
                days_ago = lookback_days - i
                return ("golden_cross", days_ago)

            # 死叉检测：短期均线下穿长期均线
            if prev_short >= prev_long and curr_short < curr_long:
                days_ago = lookback_days - i
                return ("death_cross", days_ago)

        return None

    def _calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        计算技术指标

        Args:
            df: K 线数据

        Returns:
            包含技术指标的 DataFrame
        """
        df = df.copy()

        # 计算 MA5
        df['MA5'] = df['close'].rolling(window=5).mean()

        # 计算乖离率
        df['bias_ma5'] = (df['close'] - df['MA5']) / df['MA5'] * 100

        return df

    def _score_signals(self, signals: List[GoldenCrossSignal]) -> List[GoldenCrossSignal]:
        """
        对信号进行评分

        评分维度：
        1. 信号类型（金叉/死叉）- 30 分
        2. 信号时效性（越近越好）- 20 分
        3. 趋势状态（多头排列加分）- 20 分
        4. 乖离率（适中加分）- 15 分
        5. MACD 状态（金叉加分）- 15 分

        Args:
            signals: 待评分的信号列表

        Returns:
            已评分的信号列表
        """
        for signal in signals:
            score = 0.0

            # 1. 信号类型评分（30 分）
            if signal.signal_type == "golden_cross":
                score += 30
            else:
                # 死叉作为卖出信号，评分较低
                score += 10

            # 2. 时效性评分（20 分）- 越近越好
            if signal.cross_days_ago == 0:
                score += 20
            elif signal.cross_days_ago == 1:
                score += 18
            elif signal.cross_days_ago == 2:
                score += 15
            elif signal.cross_days_ago <= 4:
                score += 10
            else:
                score += 5

            # 3. 趋势状态评分（20 分）
            trend_scores = {
                "强势多头": 20,
                "多头排列": 18,
                "弱势多头": 12,
                "盘整": 10,
                "弱势空头": 6,
                "空头排列": 3,
                "强势空头": 0,
            }
            score += trend_scores.get(signal.trend_status, 10)

            # 4. 乖离率评分（15 分）- 接近 0 最好
            bias = abs(signal.bias_ma5)
            if bias < 2:
                score += 15
            elif bias < 4:
                score += 12
            elif bias < self.bias_threshold:
                score += 8
            else:
                score += 3

            # 5. MACD 状态评分（15 分）
            macd_scores = {
                "零轴上金叉": 15,
                "金叉": 12,
                "上穿零轴": 10,
                "多头": 8,
                "中性": 5,
                "空头": 3,
                "下穿零轴": 0,
                "死叉": 0,
            }
            score += macd_scores.get(signal.macd_status, 5)

            signal.score = round(score, 2)

        return signals

    def filter_signals(
        self,
        signals: List[GoldenCrossSignal],
        min_score: Optional[float] = None,
        top_n: Optional[int] = None,
        signal_type: Optional[str] = None
    ) -> List[GoldenCrossSignal]:
        """
        过滤和筛选信号

        Args:
            signals: 信号列表
            min_score: 最低评分阈值
            top_n: 返回前 N 个
            signal_type: 信号类型过滤（"golden_cross" 或 "death_cross"）

        Returns:
            过滤后的信号列表
        """
        result = signals.copy()

        # 信号类型过滤
        if signal_type:
            result = [s for s in result if s.signal_type == signal_type]

        # 评分过滤
        score_threshold = min_score or self.min_score
        result = [s for s in result if s.score >= score_threshold]

        # 数量限制
        limit = top_n or self.top_n
        result = result[:limit]

        return result

    def generate_report(self, signals: List[GoldenCrossSignal]) -> str:
        """
        生成选股报告（Markdown 格式）

        Args:
            signals: 信号列表

        Returns:
            Markdown 格式的报告
        """
        if not signals:
            return "# 金叉死叉法选股报告\n\n**扫描时间**: {}\n\n暂无符合条件的股票。".format(
                datetime.now().strftime("%Y-%m-%d %H:%M")
            )

        report = []
        report.append("# 金叉死叉法选股报告")
        report.append("")
        report.append(f"**扫描时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        report.append(f"**策略**: MA{self.ma_short}/{self.ma_long} 金叉死叉法")
        report.append(f"**检测窗口**: {self.lookback_days}日")
        report.append(f"**乖离率阈值**: {self.bias_threshold}%")
        report.append(f"**信号数量**: {len(signals)}")
        report.append("")
        report.append("---")
        report.append("")

        # 统计信息
        golden_count = len([s for s in signals if s.signal_type == "golden_cross"])
        death_count = len([s for s in signals if s.signal_type == "death_cross"])
        avg_score = sum(s.score for s in signals) / len(signals) if signals else 0

        report.append("## 统计信息")
        report.append("")
        report.append(f"- 金叉信号：{golden_count} 个")
        report.append(f"- 死叉信号：{death_count} 个")
        report.append(f"- 平均评分：{avg_score:.2f}")
        report.append("")
        report.append("---")
        report.append("")

        # 金叉信号列表（买入机会）
        golden_signals = [s for s in signals if s.signal_type == "golden_cross"]
        if golden_signals:
            report.append("## 🟢 金叉信号（买入机会）")
            report.append("")

            for i, signal in enumerate(golden_signals[:20], 1):  # 最多显示前 20 只
                report.append(f"### {i}. {signal.name} ({signal.code})")
                report.append("")
                report.append(f"- **综合评分**: {signal.score:.2f} / 100")
                report.append(f"- **信号类型**: MA{signal.ma_short} 上穿 MA{signal.ma_long}（{signal.cross_days_ago}日前）")
                report.append(f"- **最新价**: {signal.price:.2f}")
                report.append(f"- **涨跌幅**: {signal.change_pct:+.2f}%")
                report.append(f"- **量比**: {signal.volume_ratio:.2f}")
                report.append(f"- **乖离率 (MA5)**: {signal.bias_ma5:+.2f}%")
                report.append(f"- **趋势状态**: {signal.trend_status}")
                report.append(f"- **MACD**: {signal.macd_status}")
                report.append("")

            if len(golden_signals) > 20:
                report.append(f"*（仅显示前 20 只，共{len(golden_signals)}只）*")
                report.append("")

        # 死叉信号列表（卖出风险）
        death_signals = [s for s in signals if s.signal_type == "death_cross"]
        if death_signals:
            report.append("## 🔴 死叉信号（卖出风险）")
            report.append("")

            for i, signal in enumerate(death_signals[:20], 1):  # 最多显示前 20 只
                report.append(f"### {i}. {signal.name} ({signal.code})")
                report.append("")
                report.append(f"- **综合评分**: {signal.score:.2f} / 100")
                report.append(f"- **信号类型**: MA{signal.ma_short} 下穿 MA{signal.ma_long}（{signal.cross_days_ago}日前）")
                report.append(f"- **最新价**: {signal.price:.2f}")
                report.append(f"- **涨跌幅**: {signal.change_pct:+.2f}%")
                report.append(f"- **量比**: {signal.volume_ratio:.2f}")
                report.append(f"- **乖离率 (MA5)**: {signal.bias_ma5:+.2f}%")
                report.append(f"- **趋势状态**: {signal.trend_status}")
                report.append(f"- **MACD**: {signal.macd_status}")
                report.append("")

            if len(death_signals) > 20:
                report.append(f"*（仅显示前 20 只，共{len(death_signals)}只）*")
                report.append("")

        report.append("---")
        report.append("")
        report.append("## 使用建议")
        report.append("")
        report.append("- **金叉信号**：MA 短周期上穿长周期，通常为买入信号，建议结合其他指标确认")
        report.append("- **死叉信号**：MA 短周期下穿长周期，通常为卖出信号，注意风险")
        report.append("- **乖离率**：过高（>{}%）可能追高，过低可能破位".format(self.bias_threshold))
        report.append("- **趋势状态**：优先选择'多头排列'或'强势多头'的股票")
        report.append("- **风险提示**：本报告仅供参考，不构成投资建议")
        report.append("")

        return "\n".join(report)

    def run_screening(
        self,
        min_score: Optional[float] = None,
        top_n: Optional[int] = None,
        signal_type: Optional[str] = None,
        symbol_list: Optional[List[str]] = None
    ) -> str:
        """
        执行完整筛选流程并返回报告

        Args:
            min_score: 最低评分阈值
            top_n: 返回前 N 个
            signal_type: 信号类型过滤
            symbol_list: 指定股票列表

        Returns:
            Markdown 格式的报告
        """
        # 扫描市场
        signals = self.scan_market(symbol_list)

        if not signals:
            return self.generate_report([])

        # 过滤信号
        filtered_signals = self.filter_signals(
            signals,
            min_score=min_score,
            top_n=top_n,
            signal_type=signal_type
        )

        # 生成报告
        report = self.generate_report(filtered_signals)

        return report


if __name__ == "__main__":
    # 测试代码
    import sys
    import os

    # 使用相对路径
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

    from src.logging_config import setup_logging
    setup_logging(log_prefix="golden_cross_test", debug=True)

    screener = GoldenCrossScreener()
    report = screener.run_screening(
        min_score=60.0,
        top_n=20,
        signal_type="golden_cross"
    )

    print("\n" + "=" * 60)
    print("金叉死叉法选股报告")
    print("=" * 60)
    print(report)
