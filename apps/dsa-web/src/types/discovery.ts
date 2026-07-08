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
  mappingSource: string;
  mappingConfidence: number;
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
  timeStopDays: number;
  exitRuleId: string;
  signalInvalidationRule?: string | null;
  signalInvalidationPrice?: number | null;
  weakMarketAction: string;
  weakMarketPositionPct: number;
  addOnRule?: string | null;
  addOnTriggerPrice?: number | null;
  addOnPositionPct: number;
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
  mappingSource: string;
  mappingConfidence: number;
  mappingCounts: Record<string, number>;
  technicalContext: Record<string, unknown>;
  marketFilter: Record<string, unknown>;
  signalVersion: string;
  features: Record<string, unknown>;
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
  signalVersion: string;
  candidates: DiscoveryCandidate[];
  news: DiscoveryNewsItem[];
  warnings: string[];
}

export interface DataQualityAuditItem {
  auditDate: string;
  scope: string;
  provider: string;
  dataset: string;
  totalChecked: number;
  successCount: number;
  failureCount: number;
  failureRate: number;
  missingCount: number;
  anomalyHighLowCount: number;
  zeroAmountCount: number;
  stCount: number;
  suspendedCount: number;
  limitUpCount: number;
  limitDownCount: number;
  details: Record<string, unknown>;
  updatedAt?: string | null;
}

export interface DataQualityAuditResponse {
  generatedAt: string;
  days: number;
  items: DataQualityAuditItem[];
}

export interface DiscoveryDecisionBucket {
  bucket: string;
  count: number;
}

export interface DiscoveryEffectivenessSummary {
  key: string;
  signals: number;
  winRate?: number | null;
  avgReturnPct?: number | null;
  falsePositiveRate?: number | null;
}

export interface DiscoveryDashboardBacktestOverview {
  engineVersion: string;
  snapshotCount: number;
  dedupedSnapshotCount: number;
  duplicateDroppedCount: number;
  evaluatedCount: number;
  completedCount: number;
  acceptedCount: number;
  horizonDays: number;
  assumptions: DiscoveryBacktestAssumptions;
  statusCounts: Record<string, number>;
}

export interface DiscoveryDashboardResponse {
  generatedAt: string;
  days: number;
  todaySignalCount: number;
  todayDecisionDistribution: DiscoveryDecisionBucket[];
  backtestOverview: DiscoveryDashboardBacktestOverview;
  portfolioSummary: DiscoveryPortfolioSummary;
  ruleSummaries: DiscoveryRuleBacktestSummary[];
  eventTypeEffectiveness: DiscoveryEffectivenessSummary[];
  mappingSourceEffectiveness: DiscoveryEffectivenessSummary[];
}

export interface DiscoveryRequestParams {
  limit?: number;
  topN?: number;
  feedMode?: 'all' | 'recommend';
  includeMarket?: boolean;
  timestamp?: number;
}

export interface DiscoveryRuleBacktestSummary {
  ruleId: string;
  signals: number;
  filledSignals: number;
  acceptedSignals: number;
  filledRate?: number | null;
  acceptedRate?: number | null;
  winRate?: number | null;
  avgReturnPct?: number | null;
  avgPortfolioContributionPct?: number | null;
  avgCostDragPct?: number | null;
  avgHoldingDays?: number | null;
  maxDrawdownPct?: number | null;
  takeProfitHitRate?: number | null;
  stopLossHitRate?: number | null;
}

export interface DiscoveryBacktestAssumptions {
  entryDelayDays: number;
  minHoldDays: number;
  fillMode: string;
  slippageBps: number;
  commissionBps: number;
  stampTaxBps: number;
  dedupeSameDay: boolean;
  signalExpiryDays: number;
  maxConcurrentPositions: number;
  maxNewPositionsPerDay: number;
  maxPositionPct: number;
  maxIndustryPositionPct: number;
  reduceAfterLosses: number;
  reducedPositionPct: number;
  weakMarketMaxTotalExposurePct: number;
  weakMarketMaxPositionPct: number;
  weakMarketSkipEntries: boolean;
}

export interface DiscoveryPortfolioSummary {
  acceptedSignals: number;
  rejectedSignals: number;
  acceptedRate?: number | null;
  totalRequestedPositionPct: number;
  totalAllocatedPositionPct: number;
  avgAllocatedPositionPct?: number | null;
  realizedReturnPct: number;
  maxDrawdownPct: number;
  lossStreakReductionActivations: number;
  statusCounts: Record<string, number>;
}

export interface DiscoveryBacktestResponse {
  engineVersion: string;
  generatedAt: string;
  snapshotCount: number;
  dedupedSnapshotCount: number;
  duplicateDroppedCount: number;
  evaluatedCount: number;
  completedCount: number;
  acceptedCount: number;
  horizonDays: number;
  days: number;
  assumptions: DiscoveryBacktestAssumptions;
  statusCounts: Record<string, number>;
  portfolioSummary: DiscoveryPortfolioSummary;
  ruleSummaries: DiscoveryRuleBacktestSummary[];
  items: Record<string, unknown>[];
}

export interface DiscoveryBacktestRequestParams {
  days?: number;
  horizonDays?: number;
  limit?: number;
  code?: string;
  actionableOnly?: boolean;
  entryDelayDays?: number;
  minHoldDays?: number;
  fillMode?: 'trigger' | 'close' | 'next_open';
  slippageBps?: number;
  commissionBps?: number;
  stampTaxBps?: number;
  dedupeSameDay?: boolean;
  signalExpiryDays?: number;
  maxConcurrentPositions?: number;
  maxNewPositionsPerDay?: number;
  maxPositionPct?: number;
  maxIndustryPositionPct?: number;
  reduceAfterLosses?: number;
  reducedPositionPct?: number;
  weakMarketMaxTotalExposurePct?: number;
  weakMarketMaxPositionPct?: number;
  weakMarketSkipEntries?: boolean;
}
