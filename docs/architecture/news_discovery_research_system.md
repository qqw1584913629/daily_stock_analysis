# News Discovery Research System

This document defines the target architecture for the FastBull-driven A-share
research pipeline.

## Goals

- Preserve every emitted signal in a backtestable form.
- Separate data ingestion, signal generation, simulation, and research
  aggregation.
- Keep AI optional and constrained to news understanding instead of letting it
  directly decide trade execution.

## Layers

### 1. Ingestion Layer

Responsibilities:

- FastBull express-news collection and local cache retention
- Realtime quote enrichment
- Daily bar / market / sector context fetches
- Data-quality audit aggregation

Current implementation:

- `src/news_intel/fastbull_collector.py`
- `src/news_intel/fastbull_store.py`
- `src/news_intel/data_quality_audit.py`

### 2. Signal Layer

Responsibilities:

- Deterministic news classification
- Stock mapping quality (`direct_stock`, `direct_prefix`, `industry`, `concept`)
- Signal versioning
- Snapshot persistence for later replay

Current implementation:

- `src/news_intel/discovery.py`
- `src/news_intel/discovery_snapshot_store.py`

Signal contract:

- `signal_version`
- `rule_id`
- `generated_at`
- `news_ids`
- `features`

## 3. Simulation Layer

Responsibilities:

- Reconstruct the exact rule that produced a signal
- Compare execution assumptions
- Enforce realistic trading constraints over time

Current implementation:

- `src/news_intel/discovery_backtest.py`

Current execution assumptions:

- A-share style `T+1` entry by default (`entry_delay_days=1`)
- Minimum holding constraint before exits (`min_hold_days=1`)
- Configurable fill modes: `trigger`, `close`, `next_open`
- Transaction friction: slippage, commission, stamp tax
- Signal-expiry enforcement from stored trade-plan validity
- Same-stock same-day signal de-duplication for research realism
- Limit-up entry blocking and limit-down exit blocking / delayed exits
- Portfolio caps for concurrent positions, daily new entries, single-position
  size, and sector exposure
- Consecutive-loss driven position-size reduction

Next upgrades:

- benchmark / equity-curve comparison
- explicit add-position / reduce-position rule replay
- execution audit reports for why signals were skipped, delayed, or expired
- market-regime-based gross exposure throttling

## 4. Research Layer

Responsibilities:

- Aggregate rule effectiveness
- Compare event-type effectiveness
- Track mapping-source false positives
- Surface data-quality trends

Current implementation:

- `src/news_intel/discovery_dashboard.py`
- `/api/v1/discovery/dashboard`
- `/api/v1/discovery/data-quality`

Recent stabilization choices:

- the dashboard response now carries a `backtest_overview` summary so product
  surfaces can render execution assumptions and status mix without triggering a
  second full backtest request
- the interactive research surface treats "full replay window not elapsed yet"
  as a first-class status instead of forcing expensive and misleading partial
  backtests on very recent signals

## 5. Product Surface Layer

Responsibilities:

- Separate the realtime candidate workflow from the slower research workflow
- Keep the UI as a thin presentation layer over typed backend contracts
- Preserve operator context during refreshes

Current implementation:

- `apps/dsa-web/src/pages/DiscoveryPage.tsx`
- `apps/dsa-web/src/api/discovery.ts`
- `apps/dsa-web/src/types/discovery.ts`

Current product split:

- candidate workspace
  - 5-second refresh cadence
  - ranked pool, candidate detail, trigger-news feed
  - meant for "what deserves attention right now?"
- research workspace
  - 30-second refresh cadence
  - dashboard aggregates, backtest summaries, portfolio overlay, data-quality audit
  - meant for "are these rules and mappings actually working over recent history?"

Boundary rule:

- The frontend should not invent portfolio logic, re-score signals, or re-aggregate rule statistics. Those definitions live in backend services so later rule changes stay backtest-consistent across CLI, API, and Web.

## Recommended Next Decomposition

The discovery system is now functionally layered, but a few files are large enough that the next architecture pass should split them along the layer boundaries that already exist conceptually.

Recommended backend split:

- `src/news_intel/discovery.py`
  - `mapping.py`
  - `quote_enrichment.py`
  - `technical_context.py`
  - `trade_plan.py`
- `src/news_intel/discovery_backtest.py`
  - `execution.py`
  - `portfolio_overlay.py`

Recommended frontend split:

- `apps/dsa-web/src/pages/DiscoveryPage.tsx`
  - `pages/discovery/CandidateWorkspace.tsx`
  - `pages/discovery/ResearchWorkspace.tsx`
  - `pages/discovery/CandidateDetail.tsx`
  - `pages/discovery/format.ts`

Why not do the full split immediately:

- signal-generation rules are still changing quickly
- typed API boundaries are already stable enough to support research
- preserving a single implementation surface during active rule tuning reduces accidental behavioral drift
- now that the dashboard and backtest contracts are stable, the next extraction can be mechanical instead of exploratory

## Performance Notes

- Discovery backtests now prefetch reusable daily bars once per stock code
  within a run instead of fetching forward windows independently for every
  stored signal snapshot.
- This optimization matters because the discovery store contains many repeated
  intraday snapshots for the same stock candidates; replaying them naïvely would
  multiply identical daily-bar fetches.

## AI Boundary

Recommended future AI usage:

- entity extraction
- event classification assistance
- impact-horizon classification
- confidence grading support

AI should not directly emit final buy/sell actions. Final execution rules should
remain deterministic so the system stays backtestable.
