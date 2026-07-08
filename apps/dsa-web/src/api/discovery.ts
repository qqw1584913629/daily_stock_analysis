import apiClient from './index';
import { toCamelCase } from './utils';
import type {
  DataQualityAuditResponse,
  DiscoveryBacktestRequestParams,
  DiscoveryBacktestResponse,
  DiscoveryDashboardResponse,
  DiscoveryRequestParams,
  DiscoveryResponse,
} from '../types/discovery';

export const discoveryApi = {
  discoverFromNews: async (params: DiscoveryRequestParams = {}): Promise<DiscoveryResponse> => {
    const response = await apiClient.get<Record<string, unknown>>('/api/v1/discovery/news', {
      params: {
        limit: params.limit,
        top_n: params.topN,
        feed_mode: params.feedMode,
        include_market: params.includeMarket,
        timestamp: params.timestamp,
      },
    });

    return toCamelCase<DiscoveryResponse>(response.data);
  },
  backtestSignals: async (params: DiscoveryBacktestRequestParams = {}): Promise<DiscoveryBacktestResponse> => {
    const response = await apiClient.get<Record<string, unknown>>('/api/v1/discovery/backtest', {
      params: {
        days: params.days,
        horizon_days: params.horizonDays,
        limit: params.limit,
        code: params.code,
        actionable_only: params.actionableOnly,
        entry_delay_days: params.entryDelayDays,
        min_hold_days: params.minHoldDays,
        fill_mode: params.fillMode,
        slippage_bps: params.slippageBps,
        commission_bps: params.commissionBps,
        stamp_tax_bps: params.stampTaxBps,
        dedupe_same_day: params.dedupeSameDay,
        signal_expiry_days: params.signalExpiryDays,
        max_concurrent_positions: params.maxConcurrentPositions,
        max_new_positions_per_day: params.maxNewPositionsPerDay,
        max_position_pct: params.maxPositionPct,
        max_industry_position_pct: params.maxIndustryPositionPct,
        reduce_after_losses: params.reduceAfterLosses,
        reduced_position_pct: params.reducedPositionPct,
        weak_market_max_total_exposure_pct: params.weakMarketMaxTotalExposurePct,
        weak_market_max_position_pct: params.weakMarketMaxPositionPct,
        weak_market_skip_entries: params.weakMarketSkipEntries,
      },
    });

    return toCamelCase<DiscoveryBacktestResponse>(response.data);
  },
  getDataQuality: async (days = 30): Promise<DataQualityAuditResponse> => {
    const response = await apiClient.get<Record<string, unknown>>('/api/v1/discovery/data-quality', {
      params: { days },
    });

    return toCamelCase<DataQualityAuditResponse>(response.data);
  },
  getDashboard: async (days = 30, limit = 5000, horizonDays = 5): Promise<DiscoveryDashboardResponse> => {
    const response = await apiClient.get<Record<string, unknown>>('/api/v1/discovery/dashboard', {
      params: {
        days,
        limit,
        horizon_days: horizonDays,
      },
    });

    return toCamelCase<DiscoveryDashboardResponse>(response.data);
  },
};
