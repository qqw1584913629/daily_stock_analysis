# -*- coding: utf-8 -*-
"""Lazy exports for service-layer classes."""
from importlib import import_module
from typing import Any


_EXPORTS = {
    "AnalysisService": "src.services.analysis_service",
    "BacktestService": "src.services.backtest_service",
    "HistoryService": "src.services.history_service",
    "StockService": "src.services.stock_service",
    "TaskService": "src.services.task_service",
    "get_task_service": "src.services.task_service",
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    """Load service exports on first access to avoid package import side effects."""
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    module = import_module(_EXPORTS[name])
    value = getattr(module, name)
    globals()[name] = value
    return value
