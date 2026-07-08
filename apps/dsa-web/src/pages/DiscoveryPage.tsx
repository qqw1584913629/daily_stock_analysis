import type React from 'react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ApiErrorAlert, Button } from '../components/common';
import { discoveryApi } from '../api/discovery';
import { getParsedApiError } from '../api/error';
import type { ParsedApiError } from '../api/error';
import type {
  DiscoveryCandidate,
  DiscoveryNewsItem,
  DiscoveryResponse,
  DiscoverySentiment,
  DiscoveryTradePlan,
} from '../types/discovery';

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

const AUTO_REFRESH_MS = 5000;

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

function formatPrice(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '--';
  return value.toFixed(2);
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

function decisionClass(plan?: DiscoveryTradePlan | null): string {
  switch (plan?.decisionSignal) {
    case 'buy':
      return 'text-success border-success/50 bg-success/15';
    case 'avoid':
      return 'text-danger border-danger/40 bg-danger/10';
    case 'wait_breakout':
    case 'wait_zone':
    case 'wait_pullback':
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

const Metric: React.FC<{ label: string; value: string; tone?: string }> = ({ label, value, tone = 'text-white' }) => (
  <div className="min-w-0">
    <div className="label-uppercase text-[10px]">{label}</div>
    <div className={`mt-1 text-sm font-semibold ${tone}`}>{value}</div>
  </div>
);

const DiscoveryPage: React.FC = () => {
  const [result, setResult] = useState<DiscoveryResponse | null>(null);
  const [selectedCode, setSelectedCode] = useState<string | null>(null);
  const [limit, setLimit] = useState(0);
  const [topN, setTopN] = useState(20);
  const [feedMode, setFeedMode] = useState<'all' | 'recommend'>('all');
  const [includeMarket, setIncludeMarket] = useState(true);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<ParsedApiError | null>(null);
  const loadingRef = useRef(false);

  const selectedCandidate = useMemo(() => {
    if (!result?.candidates.length) return null;
    return result.candidates.find((item) => item.code === selectedCode) || result.candidates[0];
  }, [result, selectedCode]);

  const runDiscovery = useCallback(async () => {
    if (loadingRef.current) return;
    loadingRef.current = true;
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
      loadingRef.current = false;
      setIsLoading(false);
    }
  }, [feedMode, includeMarket, limit, topN]);

  useEffect(() => {
    void runDiscovery();
    const timer = window.setInterval(() => {
      void runDiscovery();
    }, AUTO_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [runDiscovery]);

  const newsById = useMemo(() => {
    const map = new Map<string, DiscoveryNewsItem>();
    result?.news.forEach((item) => map.set(item.newsId, item));
    return map;
  }, [result]);

  return (
    <div className="min-h-screen w-full px-3 py-4 md:px-6 md:py-6 overflow-y-auto">
      <div className="mx-auto flex w-full max-w-[1440px] flex-col gap-4">
        <header className="flex flex-col gap-3 border-b border-white/5 pb-4 lg:flex-row lg:items-center lg:justify-between">
          <div className="min-w-0">
            <div className="label-uppercase">News Discovery</div>
            <h1 className="mt-1 text-2xl font-semibold text-white md:text-3xl">新闻驱动候选池</h1>
          </div>

          <div className="flex flex-wrap items-center gap-2">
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
              aria-label="扫描快讯数量，0 表示近 7 天全部"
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
              刷新
            </Button>
          </div>
        </header>

        {error ? <ApiErrorAlert error={error} /> : null}

        <section className="grid gap-3 md:grid-cols-4">
          <div className="terminal-card p-4">
            <Metric label="本地快讯" value={result ? String(result.totalNewsCount) : '--'} />
          </div>
          <div className="terminal-card p-4">
            <Metric label="本次扫描" value={result ? String(result.newsCount) : '--'} />
          </div>
          <div className="terminal-card p-4">
            <Metric label="候选" value={result ? String(result.candidateCount) : '--'} />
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
                <h2 className="mt-1 text-base font-semibold text-white">候选排名</h2>
              </div>
              <span className="text-xs text-muted">{result?.candidates.length || 0}</span>
            </div>

            <div className="flex-1 overflow-y-auto p-2">
              {isLoading && !result ? (
                <div className="p-6 text-sm text-secondary">加载中...</div>
              ) : null}
              {result?.candidates.map((candidate, index) => (
                <button
                  key={candidate.code}
                  type="button"
                  onClick={() => setSelectedCode(candidate.code)}
                  className={`mb-2 w-full rounded-lg border px-3 py-3 text-left transition-colors ${
                    selectedCandidate?.code === candidate.code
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
                        <div className="mt-0.5 text-[10px] text-muted">分 {formatScore(candidate.score)} / 热 {formatRawScore(candidate.rawScore)}</div>
                      ) : null}
                    </div>
                  </div>
                </button>
              ))}
              {result && result.candidates.length === 0 ? (
                <div className="p-6 text-sm text-secondary">暂无候选</div>
              ) : null}
            </div>
          </section>

          <section className="terminal-card min-h-0 overflow-hidden">
            {selectedCandidate ? (
              <CandidateDetail candidate={selectedCandidate} newsById={newsById} />
            ) : (
              <div className="p-6 text-sm text-secondary">选择候选查看触发逻辑</div>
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
            </div>
          </section>
        </div>
      </div>
    </div>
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
              <span className={`rounded border px-2 py-1 text-xs font-semibold ${decisionClass(candidate.tradePlan)}`}>
                {candidate.tradePlan?.decisionLabel || '等'}
              </span>
              <span className={`rounded border px-2 py-1 text-xs ${tradePlanClass(candidate.tradePlan)}`}>
                {candidate.tradePlan?.entryLabel || '等待'}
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
        {plan?.invalidReason ? (
          <div className="mt-3 text-xs text-danger">{plan.invalidReason}</div>
        ) : null}
        {plan?.decisionReason ? (
          <div className="mt-3 text-xs text-cyan">{plan.decisionReason}</div>
        ) : null}
        {plan?.notes.length ? (
          <div className="mt-3 text-xs leading-relaxed text-secondary">{plan.notes.join(' / ')}</div>
        ) : null}
      </div>

      <div className="grid gap-3 border-b border-white/5 p-4 md:grid-cols-4">
        <Metric label="现价" value={formatNumber(candidate.price)} />
        <Metric label="涨跌幅" value={formatNumber(candidate.changePct, '%')} tone={changeTone} />
        <Metric label="量比" value={formatNumber(candidate.volumeRatio)} />
        <Metric label="换手" value={formatNumber(candidate.turnoverRate, '%')} />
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
                      {sentimentLabel[trigger.sentiment]} · {trigger.weight.toFixed(1)}
                    </span>
                  </div>
                  <div className="mt-2 text-sm leading-relaxed text-white">{trigger.title}</div>
                  <div className="mt-2 text-xs text-secondary">
                    {trigger.reason}
                    {news?.industries.length ? ` · ${news.industries.join(' / ')}` : ''}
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
