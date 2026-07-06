# -*- coding: utf-8 -*-
"""Lazy exports for data-provider strategy classes and helpers."""
from importlib import import_module
from typing import Any


_EXPORTS = {
    "BaseFetcher": "data_provider.base",
    "DataFetcherManager": "data_provider.base",
    "EfinanceFetcher": "data_provider.efinance_fetcher",
    "AkshareFetcher": "data_provider.akshare_fetcher",
    "TushareFetcher": "data_provider.tushare_fetcher",
    "PytdxFetcher": "data_provider.pytdx_fetcher",
    "BaostockFetcher": "data_provider.baostock_fetcher",
    "YfinanceFetcher": "data_provider.yfinance_fetcher",
    "is_hk_stock_code": "data_provider.akshare_fetcher",
    "is_us_index_code": "data_provider.us_index_mapping",
    "is_us_stock_code": "data_provider.us_index_mapping",
    "get_us_index_yf_symbol": "data_provider.us_index_mapping",
    "US_INDEX_MAPPING": "data_provider.us_index_mapping",
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    """Load provider exports on first access to keep package imports lightweight."""
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    module = import_module(_EXPORTS[name])
    value = getattr(module, name)
    globals()[name] = value
    return value
