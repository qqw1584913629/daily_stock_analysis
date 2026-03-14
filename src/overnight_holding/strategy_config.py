# -*- coding: utf-8 -*-
"""
===================================
Strategy Config - 策略配置加载器
===================================

支持从 YAML 文件加载选股策略配置，包括：
- 筛选条件（涨幅、量比、换手率等）
- 评分权重（技术、新闻、资金、板块）
- 风险控制参数
- 持仓周期
"""

import logging
import os
from typing import Dict, Any, List, Optional
import yaml

logger = logging.getLogger(__name__)


class StrategyConfig:
    """
    Strategy configuration loader

    Features:
    1. Load strategy from YAML file
    2. Validate configuration
    3. Provide default values
    4. Support multiple strategies
    """

    DEFAULT_STRATEGY_DIR = "strategies/screening"

    @staticmethod
    def load(strategy_name: str, strategy_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Load strategy configuration from YAML file

        Args:
            strategy_name: Strategy name (without .yaml extension)
            strategy_dir: Strategy directory, defaults to DEFAULT_STRATEGY_DIR

        Returns:
            Strategy configuration dict

        Raises:
            FileNotFoundError: If strategy file not found
            ValueError: If configuration is invalid
        """
        if strategy_dir is None:
            strategy_dir = StrategyConfig.DEFAULT_STRATEGY_DIR

        # Build file path
        yaml_path = os.path.join(strategy_dir, f"{strategy_name}.yaml")

        if not os.path.exists(yaml_path):
            raise FileNotFoundError(f"Strategy file not found: {yaml_path}")

        # Load YAML
        try:
            with open(yaml_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)

            if not config:
                raise ValueError(f"Empty strategy configuration: {yaml_path}")

            # Validate configuration
            StrategyConfig._validate(config, strategy_name)

            logger.info(f"Strategy loaded: {strategy_name} from {yaml_path}")

            return config

        except yaml.YAMLError as e:
            raise ValueError(f"Invalid YAML syntax in {yaml_path}: {e}")

    @staticmethod
    def _validate(config: Dict[str, Any], strategy_name: str):
        """
        Validate strategy configuration

        Args:
            config: Strategy configuration dict
            strategy_name: Strategy name for error messages

        Raises:
            ValueError: If configuration is invalid
        """
        # Required fields
        required_fields = ['name', 'display_name', 'strategy_type', 'description']
        for field in required_fields:
            if field not in config:
                raise ValueError(f"Strategy '{strategy_name}' missing required field: {field}")

        # Validate strategy_type
        valid_types = ['screening', 'timing', 'portfolio']
        if config['strategy_type'] not in valid_types:
            raise ValueError(f"Invalid strategy_type: {config['strategy_type']}, "
                           f"must be one of {valid_types}")

        # Validate filters (if present)
        if 'filters' in config:
            filters = config['filters']
            if not isinstance(filters, dict):
                raise ValueError(f"Strategy '{strategy_name}' filters must be a dict")

        # Validate scoring (if present)
        if 'scoring' in config:
            scoring = config['scoring']
            if not isinstance(scoring, dict):
                raise ValueError(f"Strategy '{strategy_name}' scoring must be a dict")

            # Check if weights sum to reasonable value
            total_weight = sum(scoring.values())
            if total_weight <= 0:
                raise ValueError(f"Strategy '{strategy_name}' scoring weights must be positive")

        # Validate risk_control (if present)
        if 'risk_control' in config:
            risk_control = config['risk_control']
            if not isinstance(risk_control, dict):
                raise ValueError(f"Strategy '{strategy_name}' risk_control must be a dict")

    @staticmethod
    def list_strategies(strategy_dir: Optional[str] = None) -> List[str]:
        """
        List all available strategies

        Args:
            strategy_dir: Strategy directory, defaults to DEFAULT_STRATEGY_DIR

        Returns:
            List of strategy names (without .yaml extension)
        """
        if strategy_dir is None:
            strategy_dir = StrategyConfig.DEFAULT_STRATEGY_DIR

        if not os.path.exists(strategy_dir):
            logger.warning(f"Strategy directory not found: {strategy_dir}")
            return []

        strategies = []
        for filename in os.listdir(strategy_dir):
            if filename.endswith('.yaml') or filename.endswith('.yml'):
                strategy_name = filename.rsplit('.', 1)[0]
                strategies.append(strategy_name)

        return sorted(strategies)

    @staticmethod
    def get_default_config() -> Dict[str, Any]:
        """
        Get default strategy configuration

        Returns:
            Default configuration dict
        """
        return {
            'name': 'default',
            'display_name': '默认策略',
            'strategy_type': 'screening',
            'description': '默认选股策略',
            'filters': {
                'change_pct': {'min': 3.0, 'max': 5.0},
                'volume_ratio': {'min': 1.0},
                'turnover_rate': {'min': 5.0, 'max': 10.0},
                'market_cap': {'min': 50, 'max': 200},
            },
            'scoring': {
                'technical': 0.50,
                'news': 0.30,
                'fund_flow': 0.10,
                'sector': 0.10,
            },
            'risk_control': {
                'exclude_st': True,
                'max_limit_up_days': 2,
                'max_bias': 10.0,
                'time_window': '14:30-15:00',
            },
            'holding_period': 1,
        }


class MultiStrategyScreener:
    """
    Multi-strategy screener

    Features:
    1. Run multiple strategies in parallel
    2. Aggregate results
    3. Compare strategy performance
    """

    def __init__(self, strategy_dir: Optional[str] = None):
        """
        Initialize multi-strategy screener

        Args:
            strategy_dir: Strategy directory
        """
        self.strategy_dir = strategy_dir or StrategyConfig.DEFAULT_STRATEGY_DIR
        self.strategies: Dict[str, Dict[str, Any]] = {}

    def load_strategies(self, strategy_names: List[str]):
        """
        Load multiple strategies

        Args:
            strategy_names: List of strategy names
        """
        for name in strategy_names:
            try:
                config = StrategyConfig.load(name, self.strategy_dir)
                self.strategies[name] = config
                logger.info(f"Loaded strategy: {name}")
            except Exception as e:
                logger.error(f"Failed to load strategy '{name}': {e}")

    def run(self, strategies: Optional[List[str]] = None, date: str = None) -> Dict[str, List[str]]:
        """
        Run multiple strategies and return results

        Args:
            strategies: List of strategy names to run, None = all loaded
            date: Date to run strategies (for backtesting), None = today

        Returns:
            Dict mapping strategy name to list of selected stock codes
        """
        if strategies is None:
            strategies = list(self.strategies.keys())

        results = {}

        for strategy_name in strategies:
            if strategy_name not in self.strategies:
                logger.warning(f"Strategy not loaded: {strategy_name}")
                continue

            try:
                # Run strategy
                selected_stocks = self._run_single_strategy(strategy_name, date)
                results[strategy_name] = selected_stocks

                logger.info(f"Strategy '{strategy_name}' selected {len(selected_stocks)} stocks")

            except Exception as e:
                logger.error(f"Failed to run strategy '{strategy_name}': {e}")
                results[strategy_name] = []

        return results

    def _run_single_strategy(self, strategy_name: str, date: Optional[str]) -> List[str]:
        """
        Run a single strategy

        Args:
            strategy_name: Strategy name
            date: Date to run (for backtesting)

        Returns:
            List of selected stock codes
        """
        from src.overnight_holding.screener import OvernightScreener

        config = self.strategies[strategy_name]

        # Create screener with strategy config
        screener = OvernightScreener()

        # Apply strategy filters
        if 'filters' in config:
            filters = config['filters']
            if 'change_pct' in filters:
                screener.gain_min = filters['change_pct'].get('min', 3.0)
                screener.gain_max = filters['change_pct'].get('max', 5.0)
            if 'volume_ratio' in filters:
                screener.volume_ratio_min = filters['volume_ratio'].get('min', 1.0)
            if 'turnover_rate' in filters:
                screener.turnover_min = filters['turnover_rate'].get('min', 5.0)
                screener.turnover_max = filters['turnover_rate'].get('max', 10.0)
            if 'market_cap' in filters:
                screener.mv_min = filters['market_cap'].get('min', 50.0)
                screener.mv_max = filters['market_cap'].get('max', 200.0)

        # Run screening
        candidates = screener.screen_stocks()

        if not candidates:
            return []

        # Apply scoring weights
        if 'scoring' in config:
            scoring = config['scoring']
            # Convert to weight string format
            weight_parts = []
            for key, value in scoring.items():
                # Map strategy config keys to screener keys
                key_map = {
                    'technical': 'tech',
                    'news': 'news',
                    'fund_flow': 'fund',
                    'sector': 'sector',
                }
                screener_key = key_map.get(key, key)
                weight_parts.append(f"{screener_key}:{value*100}")

            screener.config.overnight_score_weights = ','.join(weight_parts)

        # Score candidates
        scored = screener.score_candidates_enhanced(candidates)

        # Return top stocks
        return [s['code'] for s in scored[:20]]


if __name__ == "__main__":
    # Test code
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

    from src.logging_config import setup_logging
    setup_logging(log_prefix="strategy_config_test", debug=True)

    print("\n=== Strategy Config Test ===")

    # Test 1: List strategies
    print("\n[Test 1] List available strategies")
    strategies = StrategyConfig.list_strategies()
    print(f"Found {len(strategies)} strategies: {strategies}")

    # Test 2: Load default config
    print("\n[Test 2] Load default config")
    default_config = StrategyConfig.get_default_config()
    print(f"Default strategy: {default_config['name']}")
    print(f"Filters: {default_config['filters']}")
    print(f"Scoring: {default_config['scoring']}")

    # Test 3: Validate config
    print("\n[Test 3] Validate config")
    try:
        StrategyConfig._validate(default_config, 'default')
        print("Validation passed")
    except ValueError as e:
        print(f"Validation failed: {e}")

    print("\nTest completed")
