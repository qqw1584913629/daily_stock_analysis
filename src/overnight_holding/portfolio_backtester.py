# -*- coding: utf-8 -*-
"""
===================================
Portfolio Backtester - 组合回测系统
===================================

对选股策略进行历史回测验证，包括：
- 历史选股模拟
- 组合收益计算
- 基准对比（沪深300）
- 统计指标（胜率、夏普比率、最大回撤）
"""

import logging
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class BacktestReport:
    """Backtest report"""
    strategy_name: str
    start_date: str
    end_date: str
    total_return: float  # 总收益率（%）
    annualized_return: float  # 年化收益率（%）
    win_rate: float  # 胜率（%）
    sharpe_ratio: float  # 夏普比率
    max_drawdown: float  # 最大回撤（%）
    benchmark_return: float  # 基准收益率（%）
    excess_return: float  # 超额收益（%）
    trade_count: int  # 交易次数
    avg_holding_days: float  # 平均持仓天数

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict"""
        return {
            'strategy_name': self.strategy_name,
            'start_date': self.start_date,
            'end_date': self.end_date,
            'total_return': round(self.total_return, 2),
            'annualized_return': round(self.annualized_return, 2),
            'win_rate': round(self.win_rate, 2),
            'sharpe_ratio': round(self.sharpe_ratio, 2),
            'max_drawdown': round(self.max_drawdown, 2),
            'benchmark_return': round(self.benchmark_return, 2),
            'excess_return': round(self.excess_return, 2),
            'trade_count': self.trade_count,
            'avg_holding_days': round(self.avg_holding_days, 1),
        }


class PortfolioBacktester:
    """
    Portfolio backtester for screening strategies

    Features:
    1. Historical stock selection simulation
    2. Portfolio return calculation (equal weight)
    3. Benchmark comparison (CSI 300)
    4. Performance metrics (win rate, Sharpe, drawdown)
    """

    def __init__(self, fetcher_manager):
        """
        Initialize backtester

        Args:
            fetcher_manager: DataFetcherManager instance
        """
        self.fetcher_manager = fetcher_manager

    def backtest_strategy(
        self,
        strategy_name: str,
        start_date: str,
        end_date: str,
        holding_days: int = 5,
        top_n: int = 10
    ) -> BacktestReport:
        """
        Backtest a strategy over historical period

        Args:
            strategy_name: Strategy name
            start_date: Start date (YYYY-MM-DD)
            end_date: End date (YYYY-MM-DD)
            holding_days: Holding period in days
            top_n: Number of stocks to hold in portfolio

        Returns:
            BacktestReport object
        """
        logger.info(f"Starting backtest: {strategy_name} from {start_date} to {end_date}")

        # Get trading days
        trading_days = self._get_trading_days(start_date, end_date)

        if not trading_days:
            logger.error("No trading days found in the period")
            return self._empty_report(strategy_name, start_date, end_date)

        logger.info(f"Found {len(trading_days)} trading days")

        # Run backtest
        trades = []
        for i, date in enumerate(trading_days[:-holding_days]):
            try:
                # Select stocks on this date
                selected_stocks = self._select_stocks_on_date(strategy_name, date, top_n)

                if not selected_stocks:
                    logger.debug(f"No stocks selected on {date}")
                    continue

                # Calculate portfolio return
                entry_date = date
                exit_date = trading_days[min(i + holding_days, len(trading_days) - 1)]

                portfolio_return = self._calculate_portfolio_return(
                    selected_stocks, entry_date, exit_date
                )

                if portfolio_return is not None:
                    trades.append({
                        'entry_date': entry_date,
                        'exit_date': exit_date,
                        'stocks': selected_stocks,
                        'return': portfolio_return,
                        'holding_days': holding_days,
                    })

                    logger.debug(f"Trade on {entry_date}: {len(selected_stocks)} stocks, "
                               f"return={portfolio_return:.2f}%")

            except Exception as e:
                logger.debug(f"Failed to process date {date}: {e}")
                continue

        if not trades:
            logger.warning("No successful trades in backtest period")
            return self._empty_report(strategy_name, start_date, end_date)

        # Calculate metrics
        report = self._generate_report(
            strategy_name, start_date, end_date, trades, holding_days
        )

        logger.info(f"Backtest completed: total_return={report.total_return:.2f}%, "
                   f"win_rate={report.win_rate:.2f}%")

        return report

    def _get_trading_days(self, start_date: str, end_date: str) -> List[str]:
        """
        Get trading days in the period

        Args:
            start_date: Start date
            end_date: End date

        Returns:
            List of trading days (YYYY-MM-DD)
        """
        try:
            import akshare as ak

            # Get trading calendar
            df = ak.tool_trade_date_hist_sina()

            if df is None or df.empty:
                return []

            # Filter by date range
            df['trade_date'] = pd.to_datetime(df['trade_date'])
            start = pd.to_datetime(start_date)
            end = pd.to_datetime(end_date)

            df = df[(df['trade_date'] >= start) & (df['trade_date'] <= end)]

            trading_days = df['trade_date'].dt.strftime('%Y-%m-%d').tolist()

            return trading_days

        except Exception as e:
            logger.debug(f"Failed to get trading days: {e}")
            return []

    def _select_stocks_on_date(
        self,
        strategy_name: str,
        date: str,
        top_n: int
    ) -> List[str]:
        """
        Select stocks on a specific date (simulated)

        Args:
            strategy_name: Strategy name
            date: Date (YYYY-MM-DD)
            top_n: Number of stocks to select

        Returns:
            List of stock codes
        """
        # Note: This is a simplified simulation
        # In real backtest, we would need historical screening data
        # For now, return empty list (placeholder)
        return []

    def _calculate_portfolio_return(
        self,
        stock_codes: List[str],
        entry_date: str,
        exit_date: str
    ) -> Optional[float]:
        """
        Calculate equal-weight portfolio return

        Args:
            stock_codes: List of stock codes
            entry_date: Entry date
            exit_date: Exit date

        Returns:
            Portfolio return (%) or None if calculation fails
        """
        if not stock_codes:
            return None

        returns = []

        for code in stock_codes:
            try:
                # Get price data
                result = self.fetcher_manager.get_daily_data(code, entry_date, exit_date)
                df = result[0] if isinstance(result, tuple) else result

                if df is None or len(df) < 2:
                    continue

                # Calculate return
                entry_price = df.iloc[0]['close']
                exit_price = df.iloc[-1]['close']

                stock_return = (exit_price - entry_price) / entry_price * 100

                returns.append(stock_return)

            except Exception as e:
                logger.debug(f"Failed to calculate return for {code}: {e}")
                continue

        if not returns:
            return None

        # Equal weight average
        portfolio_return = np.mean(returns)

        return portfolio_return

    def _generate_report(
        self,
        strategy_name: str,
        start_date: str,
        end_date: str,
        trades: List[Dict[str, Any]],
        holding_days: int
    ) -> BacktestReport:
        """
        Generate backtest report from trades

        Args:
            strategy_name: Strategy name
            start_date: Start date
            end_date: End date
            trades: List of trade dicts
            holding_days: Holding period

        Returns:
            BacktestReport object
        """
        # Extract returns
        returns = [t['return'] for t in trades]

        # Total return (cumulative)
        total_return = np.sum(returns)

        # Annualized return
        days = (datetime.strptime(end_date, '%Y-%m-%d') -
                datetime.strptime(start_date, '%Y-%m-%d')).days
        years = days / 365.0
        annualized_return = (1 + total_return / 100) ** (1 / years) - 1
        annualized_return *= 100

        # Win rate
        winning_trades = len([r for r in returns if r > 0])
        win_rate = winning_trades / len(returns) * 100

        # Sharpe ratio (simplified)
        mean_return = np.mean(returns)
        std_return = np.std(returns)
        sharpe_ratio = mean_return / std_return if std_return > 0 else 0

        # Max drawdown
        cumulative_returns = np.cumsum(returns)
        running_max = np.maximum.accumulate(cumulative_returns)
        drawdowns = cumulative_returns - running_max
        max_drawdown = np.min(drawdowns)

        # Benchmark return (placeholder - would need actual CSI 300 data)
        benchmark_return = 0.0

        # Excess return
        excess_return = total_return - benchmark_return

        return BacktestReport(
            strategy_name=strategy_name,
            start_date=start_date,
            end_date=end_date,
            total_return=total_return,
            annualized_return=annualized_return,
            win_rate=win_rate,
            sharpe_ratio=sharpe_ratio,
            max_drawdown=max_drawdown,
            benchmark_return=benchmark_return,
            excess_return=excess_return,
            trade_count=len(trades),
            avg_holding_days=holding_days,
        )

    def _empty_report(
        self,
        strategy_name: str,
        start_date: str,
        end_date: str
    ) -> BacktestReport:
        """
        Generate empty report (no trades)

        Args:
            strategy_name: Strategy name
            start_date: Start date
            end_date: End date

        Returns:
            Empty BacktestReport
        """
        return BacktestReport(
            strategy_name=strategy_name,
            start_date=start_date,
            end_date=end_date,
            total_return=0.0,
            annualized_return=0.0,
            win_rate=0.0,
            sharpe_ratio=0.0,
            max_drawdown=0.0,
            benchmark_return=0.0,
            excess_return=0.0,
            trade_count=0,
            avg_holding_days=0.0,
        )


if __name__ == "__main__":
    # Test code
    import sys
    import os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

    from src.logging_config import setup_logging
    from data_provider.base import DataFetcherManager

    setup_logging(log_prefix="backtest_test", debug=True)

    print("\n=== Portfolio Backtester Test ===")

    fetcher_manager = DataFetcherManager()
    backtester = PortfolioBacktester(fetcher_manager)

    # Test: Get trading days
    print("\n[Test] Get trading days")
    trading_days = backtester._get_trading_days('2024-01-01', '2024-01-31')
    print(f"Trading days in Jan 2024: {len(trading_days)}")
    if trading_days:
        print(f"First day: {trading_days[0]}, Last day: {trading_days[-1]}")

    # Test: Calculate portfolio return
    print("\n[Test] Calculate portfolio return")
    test_stocks = ['600519', '000001']
    portfolio_return = backtester._calculate_portfolio_return(
        test_stocks, '2024-01-02', '2024-01-05'
    )
    if portfolio_return is not None:
        print(f"Portfolio return: {portfolio_return:.2f}%")
    else:
        print("Failed to calculate return")

    print("\nTest completed")
