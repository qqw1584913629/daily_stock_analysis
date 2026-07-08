import type React from 'react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ApiErrorAlert, Button } from '../components/common';
import { discoveryApi } from '../api/discovery';
import { getParsedApiError } from '../api/error';
import type { ParsedApiError } from '../api/error';
import type {
  DataQualityAuditItem,
  DiscoveryCandidate,
  DiscoveryDashboardResponse,
  DiscoveryNewsItem,
  DiscoveryResponse,
  DiscoverySentiment,
  DiscoveryTradePlan,
} from '../types/discovery';

const AUTO_REFRESH_MS = 5000;
const RESEARCH_REFRESH_MS = 120000;

const sentimentLabel: Record<DiscoverySentiment, string> = {
  bullish: '利好',
  bearish: '利空',
  neutral: '中性',
};

const sentimentClass: Record<DiscoverySentiment, string> = {
  bullish: 'text-success',
  bearish: 'text-danger',
  neutral: 'text-secondary',
};

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function formatNumber(value?: number | null, suffix = ''): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '--';
  return `${value.toFixed(2)}${suffix}`;
}

function formatPercent(value?: number | null): string {
  return formatNumber(value, '%');
}

function formatPrice(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '--';
  return value.toFixed(2);
}

function formatInteger(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '--';
  return String(Math.round(value));
}

function formatScore(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '--';
  return Math.max(0, Math.min(100, value)).toFixed(1);
}

function formatRawScore(value?: number | null): string | null {
  if (value === null || value === undefined || Number.isNaN(value)) return null;
  return value.toFixed(1);
}

function formatEntryZone(plan?: DiscoveryTradePlan | null): string {
  if (!plan?.entryLow || !plan.entryHigh) return '--';
  if (plan.entryLow === plan.entryHigh) return formatPrice(plan.entryLow);
  return `${formatPrice(plan.entryLow)}-${formatPrice(plan.entryHigh)}`;
}

function formatRecordNumber(record: Record<string, unknown> | undefined, key: string, suffix = ''): string {
  const value = record?.[key];
  if (typeof value !== 'number' || Number.isNaN(value)) return '--';
  return `${value.toFixed(1)}${suffix}`;
}

function decisionClass(plan?: DiscoveryTradePlan | null): string {
  switch (plan?.decisionSignal) {
    case 'buy':
      return 'text-success border-success/50 bg-success/15';
    case 'avoid':
      return 'text-danger border-danger/40 bg-danger/10';
    case 'wait_breakout':
    case 'wait_zone':
    case 'wait_pullback':
    case 'wait_filter':
      return 'text-warning border-warning/40 bg-warning/10';
    default:
      return 'text-muted border-white/10 bg-white/5';
  }
}

function tradePlanClass(plan?: DiscoveryTradePlan | null): string {
  switch (plan?.entrySignal) {
    case 'buy_breakout':
    case 'buy_zone':
      return 'text-cyan border-cyan/30 bg-cyan/5';
    case 'buy_pullback':
      return 'text-warning border-warning/30 bg-warning/5';
    case 'avoid':
      return 'text-danger border-danger/40 bg-danger/10';
    default:
      return 'text-muted border-white/10 bg-white/5';
  }
}

function mappingLabel(source?: string): string {
  switch (source) {
    case 'direct_stock':
      return '直接点名';
    case 'direct_prefix':
      return '公司前缀';
    case 'industry':
      return '行业映射';
    case 'concept':
      return '概念联想';
    default:
      return '未知映射';
  }
}

function signedTone(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return 'text-white';
  return value >= 0 ? 'text-success' : 'text-danger';
}

const Metric: React.FC<{ label: string; value: string; tone?: string }> = ({ label, value, tone = 'text-white' }) => (
  <div className="min-w-0">
    <div className="label-uppercase text-[10px]">{label}</div>
    <div className={`mt-1 text-sm font-semibold ${tone}`}>{value}</div>
  </div>
);

const ViewToggle: React.FC<{
  value: 'candidates' | 'research';
  onChange: (value: 'candidates' | 'research') => void;
}> = ({ value, onChange }) => (
  <div className="inline-flex h-10 rounded-lg border border-white/10 bg-elevated p-1">
    {[
      { key: 'candidates', label: '候选池' },
      { key: 'research', label: '研究面板' },
    ].map((item) => (
      <button
        key={item.key}
        type="button"
        onClick={() => onChange(item.key as 'candidates' | 'research')}
        className={`rounded-md px-3 text-sm transition-colors ${
          value === item.key ? 'bg-cyan/15 text-cyan' : 'text-secondary hover:text-white'
        }`}
      >
        {item.label}
      </button>
    ))}
  </div>
);

const EmptyPanel: React.FC<{ text: string }> = ({ text }) => (
  <div className="p-6 text-sm text-secondary">{text}</div>
);

const DiscoveryPage: React.FC = () => {
  const [activeView, setActiveView] = useState<'candidates' | 'research'>('candidates');

  const [result, setResult] = useState<DiscoveryResponse | null>(null);
  const [selectedCode, setSelectedCode] = useState<string | null>(null);
  const [limit, setLimit] = useState(0);
  const [topN, setTopN] = useState(20);
  const [feedMode, setFeedMode] = useState<'all' | 'recommend'>('all');
  const [includeMarket, setIncludeMarket] = useState(true);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<ParsedApiError | null>(null);
  const discoveryLoadingRef = useRef(false);

  const [researchDays, setResearchDays] = useState(30);
  const [researchHorizon, setResearchHorizon] = useState(5);
  const [researchLimit, setResearchLimit] = useState(5000);
  const [dashboard, setDashboard] = useState<DiscoveryDashboardResponse | null>(null);
  const [auditItems, setAuditItems] = useState<DataQualityAuditItem[]>([]);
  const [isResearchLoading, setIsResearchLoading] = useState(false);
  const [researchError, setResearchError] = useState<ParsedApiError | null>(null);
  const researchLoadingRef = useRef(false);

  const selectedCandidate = useMemo(() => {
    if (!result?.candidates.length) return null;
    return result.candidates.find((item) => item.code === selectedCode) || result.candidates[0];
  }, [result, selectedCode]);

  const newsById = useMemo(() => {
    const map = new Map<string, DiscoveryNewsItem>();
    result?.news.forEach((item) => map.set(item.newsId, item));
    return map;
  }, [result]);

  const runDiscovery = useCallback(async () => {
    if (discoveryLoadingRef.current) return;
    discoveryLoadingRef.current = true;
    setIsLoading(true);
    setError(null);
    try {
      const data = await discoveryApi.discoverFromNews({
        limit,
        topN,
        feedMode,
        includeMarket,
      });
      setResult(data);
      setSelectedCode((previousCode) => {
        if (previousCode && data.candidates.some((candidate) => candidate.code === previousCode)) {
          return previousCode;
        }
        return data.candidates[0]?.code || null;
      });
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      discoveryLoadingRef.current = false;
      setIsLoading(false);
    }
  }, [feedMode, includeMarket, limit, topN]);

  const runResearch = useCallback(async () => {
    if (researchLoadingRef.current) return;
    researchLoadingRef.current = true;
    setIsResearchLoading(true);
    setResearchError(null);
    try {
      const [dashboardPayload, auditPayload] = await Promise.all([
        discoveryApi.getDashboard(researchDays, researchLimit, researchHorizon),
        discoveryApi.getDataQuality(researchDays),
      ]);
      setDashboard(dashboardPayload);
      setAuditItems(auditPayload.items);
    } catch (err) {
      setResearchError(getParsedApiError(err));
    } finally {
      researchLoadingRef.current = false;
      setIsResearchLoading(false);
    }
  }, [researchDays, researchHorizon, researchLimit]);

  useEffect(() => {
    void runDiscovery();
    const timer = window.setInterval(() => {
      void runDiscovery();
    }, AUTO_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [runDiscovery]);

  useEffect(() => {
    if (activeView !== 'research') return;
    void runResearch();
    const timer = window.setInterval(() => {
      void runResearch();
    }, RESEARCH_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [activeView, runResearch]);

  const candidateError = activeView === 'candidates' ? error : null;
  const dashboardError = activeView === 'research' ? researchError : null;

  return (
    <div className="min-h-screen w-full overflow-y-auto px-3 py-4 md:px-6 md:py-6">
      <div className="mx-auto flex w-full max-w-[1440px] flex-col gap-4">
        <header className="flex flex-col gap-3 border-b border-white/5 pb-4 xl:flex-row xl:items-center xl:justify-between">
          <div className="min-w-0">
            <div className="label-uppercase">News Discovery</div>
            <h1 className="mt-1 text-2xl font-semibold text-white md:text-3xl">新闻驱动研究工作台</h1>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <ViewToggle value={activeView} onChange={setActiveView} />
            {activeView === 'candidates' ? (
              <>
                <select
                  value={feedMode}
                  onChange={(event) => setFeedMode(event.target.value as 'all' | 'recommend')}
                  className="h-10 rounded-lg border border-white/10 bg-elevated px-3 text-sm text-white outline-none focus:border-cyan/60"
                >
                  <option value="all">全部快讯</option>
                  <option value="recommend">推荐快讯</option>
                </select>
                <input
                  type="number"
                  min={0}
                  max={50000}
                  value={limit}
                  title="0 表示扫描本地近 7 天全部快讯"
                  onChange={(event) => setLimit(Math.max(0, Math.min(50000, Number(event.target.value) || 0)))}
                  className="h-10 w-24 rounded-lg border border-white/10 bg-elevated px-3 text-sm text-white outline-none focus:border-cyan/60"
                  aria-label="扫描快讯数量"
                />
                <input
                  type="number"
                  min={1}
                  max={100}
                  value={topN}
                  onChange={(event) => setTopN(Math.max(1, Math.min(100, Number(event.target.value) || 1)))}
                  className="h-10 w-24 rounded-lg border border-white/10 bg-elevated px-3 text-sm text-white outline-none focus:border-cyan/60"
                  aria-label="候选数量"
                />
                <label className="inline-flex h-10 items-center gap-2 rounded-lg border border-white/10 bg-elevated px-3 text-sm text-secondary">
                  <input
                    type="checkbox"
                    checked={includeMarket}
                    onChange={(event) => setIncludeMarket(event.target.checked)}
                    className="accent-cyan"
                  />
                  行情确认
                </label>
                <Button onClick={() => void runDiscovery()} isLoading={isLoading} variant="gradient">
                  刷新候选
                </Button>
              </>
            ) : (
              <>
                <select
                  value={researchDays}
                  onChange={(event) => setResearchDays(Number(event.target.value) || 30)}
                  className="h-10 rounded-lg border border-white/10 bg-elevated px-3 text-sm text-white outline-none focus:border-cyan/60"
                >
                  <option value={7}>近 7 天</option>
                  <option value={30}>近 30 天</option>
                  <option value={60}>近 60 天</option>
                </select>
                <select
                  value={researchHorizon}
                  onChange={(event) => setResearchHorizon(Number(event.target.value) || 5)}
                  className="h-10 rounded-lg border border-white/10 bg-elevated px-3 text-sm text-white outline-none focus:border-cyan/60"
                >
                  <option value={3}>3 日回放</option>
                  <option value={5}>5 日回放</option>
                  <option value={10}>10 日回放</option>
                </select>
                <input
                  type="number"
                  min={100}
                  max={50000}
                  value={researchLimit}
                  onChange={(event) => setResearchLimit(Math.max(100, Math.min(50000, Number(event.target.value) || 100)))}
                  className="h-10 w-28 rounded-lg border border-white/10 bg-elevated px-3 text-sm text-white outline-none focus:border-cyan/60"
                  aria-label="研究样本上限"
                />
                <Button onClick={() => void runResearch()} isLoading={isResearchLoading} variant="gradient">
                  刷新研究
                </Button>
              </>
            )}
          </div>
        </header>

        {candidateError ? <ApiErrorAlert error={candidateError} /> : null}
        {dashboardError ? <ApiErrorAlert error={dashboardError} /> : null}

        {activeView === 'candidates' ? (
          <CandidateWorkspace
            result={result}
            selectedCandidate={selectedCandidate}
            newsById={newsById}
            selectedCode={selectedCode}
            onSelectCode={setSelectedCode}
            isLoading={isLoading}
          />
        ) : (
          <ResearchWorkspace
            dashboard={dashboard}
            auditItems={auditItems}
            isLoading={isResearchLoading}
          />
        )}
      </div>
    </div>
  );
};

const CandidateWorkspace: React.FC<{
  result: DiscoveryResponse | null;
  selectedCandidate: DiscoveryCandidate | null;
  newsById: Map<string, DiscoveryNewsItem>;
  selectedCode: string | null;
  onSelectCode: (code: string) => void;
  isLoading: boolean;
}> = ({ result, selectedCandidate, newsById, selectedCode, onSelectCode, isLoading }) => (
  <>
    <section className="grid gap-3 md:grid-cols-4">
      <div className="terminal-card p-4">
        <Metric label="本地快讯" value={result ? String(result.totalNewsCount) : '--'} />
      </div>
      <div className="terminal-card p-4">
        <Metric label="本次扫描" value={result ? String(result.newsCount) : '--'} />
      </div>
      <div className="terminal-card p-4">
        <Metric label="候选数量" value={result ? String(result.candidateCount) : '--'} />
      </div>
      <div className="terminal-card p-4">
        <Metric label="更新时间" value={result ? formatTime(result.generatedAt) : '--'} />
      </div>
    </section>

    {result?.warnings.length ? (
      <div className="rounded-lg border border-warning/30 bg-warning/10 px-4 py-3 text-sm text-warning">
        {result.warnings.join('；')}
      </div>
    ) : null}

    <div className="grid min-h-[620px] gap-4 xl:grid-cols-[minmax(360px,420px)_minmax(0,1fr)_minmax(320px,380px)]">
      <section className="terminal-card flex min-h-0 flex-col overflow-hidden">
        <div className="flex items-center justify-between border-b border-white/5 px-4 py-3">
          <div>
            <div className="label-uppercase">Ranked Pool</div>
            <h2 className="mt-1 text-base font-semibold text-white">候选排行</h2>
          </div>
          <span className="text-xs text-muted">{result?.candidates.length || 0}</span>
        </div>

        <div className="flex-1 overflow-y-auto p-2">
          {isLoading && !result ? <EmptyPanel text="加载中..." /> : null}
          {result?.candidates.map((candidate, index) => (
            <button
              key={candidate.code}
              type="button"
              onClick={() => onSelectCode(candidate.code)}
              className={`mb-2 w-full rounded-lg border px-3 py-3 text-left transition-colors ${
                selectedCode === candidate.code
                  ? 'border-cyan/50 bg-cyan/10'
                  : 'border-white/5 bg-white/[0.03] hover:border-white/10 hover:bg-white/[0.06]'
              }`}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-muted">#{index + 1}</span>
                    <span className="truncate text-sm font-semibold text-white">
                      {candidate.name}({candidate.code})
                    </span>
                  </div>
                  <div className="mt-1 line-clamp-2 text-xs text-secondary">{candidate.reason}</div>
                </div>
                <div className="text-right">
                  <div className={`inline-flex rounded border px-2 py-0.5 text-[12px] font-semibold ${decisionClass(candidate.tradePlan)}`}>
                    {candidate.tradePlan?.decisionLabel || '等'}
                  </div>
                  <div className={`mt-1 inline-flex rounded border px-2 py-0.5 text-[10px] ${tradePlanClass(candidate.tradePlan)}`}>
                    {candidate.tradePlan?.entryLabel || '等待'}
                  </div>
                  <div className="mt-1 whitespace-nowrap text-sm font-semibold text-cyan">
                    {formatEntryZone(candidate.tradePlan)}
                  </div>
                  <div className="mt-0.5 whitespace-nowrap text-[10px] text-muted">
                    止损 {formatPrice(candidate.tradePlan?.stopLoss)}
                  </div>
                  {formatRawScore(candidate.rawScore) ? (
                    <div className="mt-0.5 text-[10px] text-muted">
                      分 {formatScore(candidate.score)} / 热 {formatRawScore(candidate.rawScore)}
                    </div>
                  ) : null}
                </div>
              </div>
            </button>
          ))}
          {result && result.candidates.length === 0 ? <EmptyPanel text="暂无候选。" /> : null}
        </div>
      </section>

      <section className="terminal-card min-h-0 overflow-hidden">
        {selectedCandidate ? (
          <CandidateDetail candidate={selectedCandidate} newsById={newsById} />
        ) : (
          <EmptyPanel text="选择候选查看触发逻辑。" />
        )}
      </section>

      <section className="terminal-card flex min-h-0 flex-col overflow-hidden">
        <div className="border-b border-white/5 px-4 py-3">
          <div className="label-uppercase">FastBull Feed</div>
          <h2 className="mt-1 text-base font-semibold text-white">中文快讯</h2>
        </div>
        <div className="flex-1 overflow-y-auto p-3">
          {result?.news.map((item) => (
            <a
              key={item.newsId}
              href={item.url}
              target="_blank"
              rel="noreferrer"
              className="mb-3 block rounded-lg border border-white/5 bg-white/[0.03] px-3 py-3 hover:border-cyan/30 hover:bg-cyan/5"
            >
              <div className="flex items-center justify-between gap-2 text-[11px] text-muted">
                <span>{formatTime(item.releasedAt)}</span>
                <span className={sentimentClass[item.sentiment]}>{sentimentLabel[item.sentiment]}</span>
              </div>
              <div className="mt-1 text-sm leading-relaxed text-white">{item.title}</div>
              {item.industries.length ? (
                <div className="mt-2 flex flex-wrap gap-1">
                  {item.industries.slice(0, 4).map((industry) => (
                    <span key={industry} className="rounded border border-white/10 px-1.5 py-0.5 text-[11px] text-secondary">
                      {industry}
                    </span>
                  ))}
                </div>
              ) : null}
            </a>
          ))}
          {!result?.news.length ? <EmptyPanel text="暂无快讯。" /> : null}
        </div>
      </section>
    </div>
  </>
);

const ResearchWorkspace: React.FC<{
  dashboard: DiscoveryDashboardResponse | null;
  auditItems: DataQualityAuditItem[];
  isLoading: boolean;
}> = ({ dashboard, auditItems, isLoading }) => {
  const decisionDistribution = useMemo(() => {
    const base = { buy: 0, wait: 0, avoid: 0 };
    dashboard?.todayDecisionDistribution.forEach((item) => {
      if (item.bucket in base) {
        base[item.bucket as keyof typeof base] = item.count;
      }
    });
    return base;
  }, [dashboard]);

  const backtestOverview = dashboard?.backtestOverview || null;
  const portfolioSummary = dashboard?.portfolioSummary || null;
  const auditRows = auditItems.slice(0, 8);

  return (
    <>
      <section className="grid gap-3 md:grid-cols-4 xl:grid-cols-8">
        <div className="terminal-card p-4">
          <Metric label="今日信号" value={dashboard ? formatInteger(dashboard.todaySignalCount) : '--'} />
        </div>
        <div className="terminal-card p-4">
          <Metric label="买" value={formatInteger(decisionDistribution.buy)} tone="text-success" />
        </div>
        <div className="terminal-card p-4">
          <Metric label="等" value={formatInteger(decisionDistribution.wait)} tone="text-warning" />
        </div>
        <div className="terminal-card p-4">
          <Metric label="不买" value={formatInteger(decisionDistribution.avoid)} tone="text-danger" />
        </div>
        <div className="terminal-card p-4">
          <Metric label="组合接纳" value={portfolioSummary ? formatInteger(portfolioSummary.acceptedSignals) : '--'} />
        </div>
        <div className="terminal-card p-4">
          <Metric label="接纳率" value={portfolioSummary ? formatPercent(portfolioSummary.acceptedRate) : '--'} />
        </div>
        <div className="terminal-card p-4">
          <Metric
            label="组合收益"
            value={portfolioSummary ? formatPercent(portfolioSummary.realizedReturnPct) : '--'}
            tone={signedTone(portfolioSummary?.realizedReturnPct)}
          />
        </div>
        <div className="terminal-card p-4">
          <Metric
            label="最大回撤"
            value={portfolioSummary ? formatPercent(portfolioSummary.maxDrawdownPct) : '--'}
            tone="text-danger"
          />
        </div>
      </section>

      <section className="terminal-card p-4">
        <div className="flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between">
          <div>
            <div className="label-uppercase">Execution Assumptions</div>
            <h2 className="mt-1 text-base font-semibold text-white">当前回放假设</h2>
            <div className="mt-3 flex flex-wrap gap-2 text-xs text-secondary">
              <span className="rounded border border-white/10 bg-white/5 px-2 py-1">
                入场延迟 {backtestOverview?.assumptions.entryDelayDays ?? '--'} 天
              </span>
              <span className="rounded border border-white/10 bg-white/5 px-2 py-1">
                最短持有 {backtestOverview?.assumptions.minHoldDays ?? '--'} 天
              </span>
              <span className="rounded border border-white/10 bg-white/5 px-2 py-1">
                成交模式 {backtestOverview?.assumptions.fillMode ?? '--'}
              </span>
              <span className="rounded border border-white/10 bg-white/5 px-2 py-1">
                最大持仓 {backtestOverview?.assumptions.maxConcurrentPositions ?? '--'}
              </span>
              <span className="rounded border border-white/10 bg-white/5 px-2 py-1">
                每日新开 {backtestOverview?.assumptions.maxNewPositionsPerDay ?? '--'}
              </span>
              <span className="rounded border border-white/10 bg-white/5 px-2 py-1">
                单票上限 {backtestOverview?.assumptions.maxPositionPct ?? '--'}%
              </span>
              <span className="rounded border border-white/10 bg-white/5 px-2 py-1">
                行业上限 {backtestOverview?.assumptions.maxIndustryPositionPct ?? '--'}%
              </span>
              <span className="rounded border border-white/10 bg-white/5 px-2 py-1">
                连亏降仓 {backtestOverview?.assumptions.reduceAfterLosses ?? '--'} 次后到 {backtestOverview?.assumptions.reducedPositionPct ?? '--'}%
              </span>
            </div>
          </div>

          <div className="min-w-0 xl:max-w-[520px]">
            <div className="label-uppercase">Status Mix</div>
            <div className="mt-3 flex flex-wrap gap-2">
              {Object.entries(backtestOverview?.statusCounts || {}).map(([key, value]) => (
                <span key={key} className="rounded border border-white/10 bg-white/5 px-2 py-1 text-xs text-secondary">
                  {key} {value}
                </span>
              ))}
              {!Object.keys(backtestOverview?.statusCounts || {}).length ? (
                <span className="text-sm text-secondary">暂无回放状态分布。</span>
              ) : null}
            </div>
          </div>
        </div>
      </section>

      {isLoading && !dashboard ? <div className="terminal-card p-6 text-sm text-secondary">加载研究数据中...</div> : null}

      <div className="grid gap-4 xl:grid-cols-2">
        <section className="terminal-card overflow-hidden">
          <div className="border-b border-white/5 px-4 py-3">
            <div className="label-uppercase">Rule Backtest</div>
            <h2 className="mt-1 text-base font-semibold text-white">规则表现</h2>
          </div>
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-sm">
              <thead className="border-b border-white/5 text-xs uppercase tracking-wide text-muted">
                <tr>
                  <th className="px-4 py-3">规则</th>
                  <th className="px-4 py-3">信号</th>
                  <th className="px-4 py-3">接纳率</th>
                  <th className="px-4 py-3">胜率</th>
                  <th className="px-4 py-3">均收益</th>
                  <th className="px-4 py-3">回撤</th>
                  <th className="px-4 py-3">止损率</th>
                </tr>
              </thead>
              <tbody>
                {(dashboard?.ruleSummaries || []).slice(0, 8).map((item) => (
                  <tr key={item.ruleId} className="border-b border-white/5">
                    <td className="px-4 py-3 font-mono text-xs text-secondary">{item.ruleId}</td>
                    <td className="px-4 py-3 text-white">{item.signals}</td>
                    <td className="px-4 py-3 text-secondary">{formatPercent(item.acceptedRate)}</td>
                    <td className="px-4 py-3 text-secondary">{formatPercent(item.winRate)}</td>
                    <td className={`px-4 py-3 ${signedTone(item.avgReturnPct)}`}>{formatPercent(item.avgReturnPct)}</td>
                    <td className="px-4 py-3 text-danger">{formatPercent(item.maxDrawdownPct)}</td>
                    <td className="px-4 py-3 text-secondary">{formatPercent(item.stopLossHitRate)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!dashboard?.ruleSummaries.length ? <EmptyPanel text="暂无规则研究结果。" /> : null}
          </div>
        </section>

        <section className="terminal-card overflow-hidden">
          <div className="border-b border-white/5 px-4 py-3">
            <div className="label-uppercase">Portfolio Overlay</div>
            <h2 className="mt-1 text-base font-semibold text-white">组合风控结果</h2>
          </div>
          <div className="grid gap-3 p-4 md:grid-cols-2 xl:grid-cols-3">
            <Metric label="已接纳信号" value={portfolioSummary ? formatInteger(portfolioSummary.acceptedSignals) : '--'} />
            <Metric label="被过滤信号" value={portfolioSummary ? formatInteger(portfolioSummary.rejectedSignals) : '--'} />
            <Metric label="均仓位" value={portfolioSummary ? formatPercent(portfolioSummary.avgAllocatedPositionPct) : '--'} />
            <Metric label="申请仓位" value={portfolioSummary ? `${portfolioSummary.totalRequestedPositionPct}%` : '--'} />
            <Metric label="实际仓位" value={portfolioSummary ? `${portfolioSummary.totalAllocatedPositionPct}%` : '--'} />
            <Metric label="降仓触发" value={portfolioSummary ? formatInteger(portfolioSummary.lossStreakReductionActivations) : '--'} />
          </div>
          <div className="border-t border-white/5 px-4 py-4">
            <div className="label-uppercase">组合过滤原因</div>
            <div className="mt-3 flex flex-wrap gap-2">
              {Object.entries(portfolioSummary?.statusCounts || {}).map(([key, value]) => (
                <span key={key} className="rounded border border-white/10 bg-white/5 px-2 py-1 text-xs text-secondary">
                  {key} {value}
                </span>
              ))}
              {!Object.keys(portfolioSummary?.statusCounts || {}).length ? (
                <span className="text-sm text-secondary">暂无组合过滤记录。</span>
              ) : null}
            </div>
          </div>
        </section>

        <section className="terminal-card overflow-hidden">
          <div className="border-b border-white/5 px-4 py-3">
            <div className="label-uppercase">Event Types</div>
            <h2 className="mt-1 text-base font-semibold text-white">新闻类型效果</h2>
          </div>
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-sm">
              <thead className="border-b border-white/5 text-xs uppercase tracking-wide text-muted">
                <tr>
                  <th className="px-4 py-3">类型</th>
                  <th className="px-4 py-3">信号</th>
                  <th className="px-4 py-3">胜率</th>
                  <th className="px-4 py-3">均收益</th>
                </tr>
              </thead>
              <tbody>
                {(dashboard?.eventTypeEffectiveness || []).slice(0, 8).map((item) => (
                  <tr key={item.key} className="border-b border-white/5">
                    <td className="px-4 py-3 text-white">{item.key}</td>
                    <td className="px-4 py-3 text-secondary">{item.signals}</td>
                    <td className="px-4 py-3 text-secondary">{formatPercent(item.winRate)}</td>
                    <td className={`px-4 py-3 ${signedTone(item.avgReturnPct)}`}>{formatPercent(item.avgReturnPct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!dashboard?.eventTypeEffectiveness.length ? <EmptyPanel text="暂无新闻类型统计。" /> : null}
          </div>
        </section>

        <section className="terminal-card overflow-hidden">
          <div className="border-b border-white/5 px-4 py-3">
            <div className="label-uppercase">Mapping Sources</div>
            <h2 className="mt-1 text-base font-semibold text-white">映射来源误报</h2>
          </div>
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-sm">
              <thead className="border-b border-white/5 text-xs uppercase tracking-wide text-muted">
                <tr>
                  <th className="px-4 py-3">来源</th>
                  <th className="px-4 py-3">信号</th>
                  <th className="px-4 py-3">胜率</th>
                  <th className="px-4 py-3">均收益</th>
                  <th className="px-4 py-3">误报率</th>
                </tr>
              </thead>
              <tbody>
                {(dashboard?.mappingSourceEffectiveness || []).slice(0, 8).map((item) => (
                  <tr key={item.key} className="border-b border-white/5">
                    <td className="px-4 py-3 text-white">{mappingLabel(item.key)}</td>
                    <td className="px-4 py-3 text-secondary">{item.signals}</td>
                    <td className="px-4 py-3 text-secondary">{formatPercent(item.winRate)}</td>
                    <td className={`px-4 py-3 ${signedTone(item.avgReturnPct)}`}>{formatPercent(item.avgReturnPct)}</td>
                    <td className="px-4 py-3 text-danger">{formatPercent(item.falsePositiveRate)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!dashboard?.mappingSourceEffectiveness.length ? <EmptyPanel text="暂无映射来源统计。" /> : null}
          </div>
        </section>

        <section className="terminal-card overflow-hidden xl:col-span-2">
          <div className="border-b border-white/5 px-4 py-3">
            <div className="label-uppercase">Data Quality Audit</div>
            <h2 className="mt-1 text-base font-semibold text-white">数据质量审计</h2>
          </div>
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-sm">
              <thead className="border-b border-white/5 text-xs uppercase tracking-wide text-muted">
                <tr>
                  <th className="px-4 py-3">日期</th>
                  <th className="px-4 py-3">数据集</th>
                  <th className="px-4 py-3">检查数</th>
                  <th className="px-4 py-3">失败率</th>
                  <th className="px-4 py-3">缺失</th>
                  <th className="px-4 py-3">高低价异常</th>
                  <th className="px-4 py-3">成交额 0</th>
                  <th className="px-4 py-3">涨/跌停</th>
                </tr>
              </thead>
              <tbody>
                {auditRows.map((item) => (
                  <tr key={`${item.auditDate}-${item.provider}-${item.dataset}`} className="border-b border-white/5">
                    <td className="px-4 py-3 text-secondary">{item.auditDate}</td>
                    <td className="px-4 py-3 text-white">
                      {item.provider} / {item.dataset}
                    </td>
                    <td className="px-4 py-3 text-secondary">{item.totalChecked}</td>
                    <td className="px-4 py-3 text-danger">{formatPercent(item.failureRate)}</td>
                    <td className="px-4 py-3 text-secondary">{item.missingCount}</td>
                    <td className="px-4 py-3 text-warning">{item.anomalyHighLowCount}</td>
                    <td className="px-4 py-3 text-warning">{item.zeroAmountCount}</td>
                    <td className="px-4 py-3 text-secondary">
                      {item.limitUpCount}/{item.limitDownCount}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!auditRows.length ? <EmptyPanel text="暂无数据质量审计结果。" /> : null}
          </div>
        </section>
      </div>
    </>
  );
};

const CandidateDetail: React.FC<{
  candidate: DiscoveryCandidate;
  newsById: Map<string, DiscoveryNewsItem>;
}> = ({ candidate, newsById }) => {
  const changeTone =
    candidate.changePct === null || candidate.changePct === undefined
      ? 'text-white'
      : candidate.changePct >= 0
        ? 'text-success'
        : 'text-danger';
  const plan = candidate.tradePlan;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="border-b border-white/5 px-5 py-4">
        <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
          <div className="min-w-0">
            <div className="label-uppercase">Candidate Detail</div>
            <h2 className="mt-1 text-2xl font-semibold text-white">
              {candidate.name}
              <span className="ml-2 text-base text-secondary">{candidate.code}</span>
            </h2>
            <div className="mt-2 flex flex-wrap gap-2">
              <span className={`rounded border px-2 py-1 text-xs font-semibold ${decisionClass(plan)}`}>
                {plan?.decisionLabel || '等'}
              </span>
              <span className={`rounded border px-2 py-1 text-xs ${tradePlanClass(plan)}`}>
                {plan?.entryLabel || '等待'}
              </span>
              <span className={`rounded border border-white/10 bg-white/5 px-2 py-1 text-xs ${sentimentClass[candidate.sentiment]}`}>
                {sentimentLabel[candidate.sentiment]}
              </span>
              <span className="rounded border border-white/10 bg-white/5 px-2 py-1 text-xs text-secondary">
                置信度 {(candidate.confidence * 100).toFixed(0)}%
              </span>
            </div>
          </div>
          <div className="text-right">
            <div className="label-uppercase">Score</div>
            <div className="mt-1 text-4xl font-semibold text-cyan">{formatScore(candidate.score)}</div>
            {formatRawScore(candidate.rawScore) ? (
              <div className="mt-1 text-xs text-muted">原始热度 {formatRawScore(candidate.rawScore)}</div>
            ) : null}
          </div>
        </div>
      </div>

      <div className="border-b border-white/5 p-4">
        <div className="mb-3 flex flex-col gap-2 md:flex-row md:items-start md:justify-between">
          <div>
            <div className="label-uppercase">Trade Plan</div>
            <div className="mt-1 flex flex-wrap gap-2">
              <span className={`inline-flex rounded border px-2 py-1 text-xs font-semibold ${decisionClass(plan)}`}>
                {plan?.decisionLabel || '等'}
              </span>
              <span className={`inline-flex rounded border px-2 py-1 text-xs ${tradePlanClass(plan)}`}>
                {plan?.entryLabel || '等待'}
              </span>
            </div>
          </div>
          <div className="text-left md:text-right">
            <div className="label-uppercase">Rule</div>
            <div className="mt-1 text-xs font-mono text-secondary">{plan?.ruleId || '--'}</div>
          </div>
        </div>

        <div className="grid gap-3 md:grid-cols-4 xl:grid-cols-8">
          <Metric label="买入区间" value={formatEntryZone(plan)} tone="text-cyan" />
          <Metric label="计划买价" value={formatPrice(plan?.plannedEntryPrice)} />
          <Metric label="当前价" value={formatPrice(plan?.currentPrice)} />
          <Metric label="触发价" value={formatPrice(plan?.triggerPrice)} />
          <Metric label="止损" value={formatPrice(plan?.stopLoss)} tone="text-danger" />
          <Metric label="止盈" value={formatPrice(plan?.takeProfit)} tone="text-success" />
          <Metric label="仓位" value={plan ? `${plan.positionPct}%` : '--'} />
          <Metric label="盈亏比" value={plan?.riskReward ? `${plan.riskReward.toFixed(2)}:1` : '--'} />
        </div>

        <div className="mt-3 grid gap-3 md:grid-cols-4">
          <Metric label="映射来源" value={mappingLabel(candidate.mappingSource)} />
          <Metric label="映射置信" value={`${(candidate.mappingConfidence * 100).toFixed(0)}%`} />
          <Metric label="市场过滤" value={formatRecordNumber(candidate.marketFilter, 'compositeScore')} />
          <Metric label="趋势分" value={formatRecordNumber(candidate.technicalContext, 'trendScore')} />
        </div>

        {plan?.invalidReason ? <div className="mt-3 text-xs text-danger">{plan.invalidReason}</div> : null}
        {plan?.decisionReason ? <div className="mt-3 text-xs text-cyan">{plan.decisionReason}</div> : null}
        {plan?.notes.length ? (
          <div className="mt-3 text-xs leading-relaxed text-secondary">{plan.notes.join(' / ')}</div>
        ) : null}
      </div>

      <div className="grid gap-3 border-b border-white/5 p-4 md:grid-cols-4">
        <Metric label="现价" value={formatPrice(candidate.price)} />
        <Metric label="涨跌幅" value={formatPercent(candidate.changePct)} tone={changeTone} />
        <Metric label="量比" value={formatNumber(candidate.volumeRatio)} />
        <Metric label="换手" value={formatPercent(candidate.turnoverRate)} />
      </div>

      <div className="flex-1 overflow-y-auto p-5">
        <div className="mb-4">
          <div className="label-uppercase">Reason</div>
          <p className="mt-2 text-sm leading-relaxed text-secondary">{candidate.reason}</p>
        </div>

        <div className="mb-4 flex flex-wrap gap-2">
          {candidate.sectors.map((sector) => (
            <span key={sector} className="rounded-lg border border-cyan/20 bg-cyan/10 px-2 py-1 text-xs text-cyan">
              {sector}
            </span>
          ))}
          {candidate.eventTypes.map((eventType) => (
            <span key={eventType} className="rounded-lg border border-white/10 bg-white/5 px-2 py-1 text-xs text-secondary">
              {eventType}
            </span>
          ))}
        </div>

        {candidate.riskFlags.length ? (
          <div className="mb-5 rounded-lg border border-danger/30 bg-danger/10 px-4 py-3">
            <div className="label-uppercase text-danger">Risk Flags</div>
            <div className="mt-2 flex flex-wrap gap-2">
              {candidate.riskFlags.map((flag) => (
                <span key={flag} className="rounded border border-danger/30 px-2 py-1 text-xs text-danger">
                  {flag}
                </span>
              ))}
            </div>
          </div>
        ) : null}

        <div>
          <div className="label-uppercase">Triggers</div>
          <div className="mt-3 flex flex-col gap-3">
            {candidate.triggers.map((trigger) => {
              const news = newsById.get(trigger.newsId);
              return (
                <a
                  key={`${candidate.code}-${trigger.newsId}`}
                  href={trigger.url}
                  target="_blank"
                  rel="noreferrer"
                  className="rounded-lg border border-white/5 bg-white/[0.03] px-4 py-3 hover:border-cyan/30 hover:bg-cyan/5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
                    <span>{formatTime(trigger.releasedAt)}</span>
                    <span className={sentimentClass[trigger.sentiment]}>
                      {sentimentLabel[trigger.sentiment]} / {trigger.weight.toFixed(1)}
                    </span>
                  </div>
                  <div className="mt-2 text-sm leading-relaxed text-white">{trigger.title}</div>
                  <div className="mt-2 text-xs text-secondary">
                    {trigger.reason}
                    {news?.industries.length ? ` / ${news.industries.join(' / ')}` : ''}
                  </div>
                </a>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};

export default DiscoveryPage;
