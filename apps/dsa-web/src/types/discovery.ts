export type DiscoverySentiment = 'bullish' | 'bearish' | 'neutral';

export type DiscoveryAction = 'focus' | 'observe' | 'risk_watch' | 'low_priority';

export interface DiscoveryTrigger {
  newsId: string;
  title: string;
  releasedAt: string;
  eventType: string;
  sentiment: DiscoverySentiment;
  reason: string;
  weight: number;
  url: string;
}

export interface DiscoveryTradePlan {
  entrySignal: string;
  entryLabel: string;
  ruleId: string;
  backtestSignal: string;
  decisionSignal: string;
  decisionLabel: string;
  decisionReason: string;
  isActionable: boolean;
  plannedEntryPrice?: number | null;
  currentPrice?: number | null;
  entryLow?: number | null;
  entryHigh?: number | null;
  triggerPrice?: number | null;
  stopLoss?: number | null;
  takeProfit?: number | null;
  riskReward?: number | null;
  positionPct: number;
  validForDays: number;
  invalidReason?: string | null;
  notes: string[];
}

export interface DiscoveryCandidate {
  code: string;
  name: string;
  score: number;
  rawScore?: number;
  sentiment: DiscoverySentiment;
  action: DiscoveryAction;
  confidence: number;
  reason: string;
  sectors: string[];
  eventTypes: string[];
  triggers: DiscoveryTrigger[];
  price?: number | null;
  changePct?: number | null;
  volumeRatio?: number | null;
  turnoverRate?: number | null;
  openPrice?: number | null;
  high?: number | null;
  low?: number | null;
  preClose?: number | null;
  riskFlags: string[];
  tradePlan?: DiscoveryTradePlan | null;
}

export interface DiscoveryNewsItem {
  newsId: string;
  title: string;
  releasedAt: string;
  source: string;
  url: string;
  tags: string[];
  important: boolean;
  eventType: string;
  sentiment: DiscoverySentiment;
  industries: string[];
}

export interface DiscoveryResponse {
  generatedAt: string;
  source: string;
  feedMode: string;
  newsCount: number;
  totalNewsCount: number;
  candidateCount: number;
  nextTimestamp?: number | null;
  candidates: DiscoveryCandidate[];
  news: DiscoveryNewsItem[];
  warnings: string[];
}

export interface DiscoveryRequestParams {
  limit?: number;
  topN?: number;
  feedMode?: 'all' | 'recommend';
  includeMarket?: boolean;
  timestamp?: number;
}
