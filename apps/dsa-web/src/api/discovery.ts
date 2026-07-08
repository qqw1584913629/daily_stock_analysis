import apiClient from './index';
import { toCamelCase } from './utils';
import type { DiscoveryRequestParams, DiscoveryResponse } from '../types/discovery';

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
};
