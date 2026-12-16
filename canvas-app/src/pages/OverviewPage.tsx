import { AlertTriangle, ArrowRight, CheckCircle2, Lock, ShieldAlert, TrendingUp } from 'lucide-react';
import {
  finals,
  injuryDiffLatest,
  leaderboard,
  ledgerRoots,
  luckTable,
  modelOutputs,
  projections,
  reviewItems,
  runtimeStatus,
} from '../data';
import { GateBadge } from '../components/GateBadge';
import { SourceLink } from '../components/SourceLink';
import type { PageId } from '../components/Layout';

interface Props {
  onNavigate: (p: PageId) => void;
}

export function OverviewPage({ onNavigate }: Props) {
  const sc = modelOutputs.summary_counts;
  const hca = modelOutputs.pinned_hca;
  const dec16 = projections.filter((g) => g.date === '2026-12-16');
  const wideDisagreements = [...dec16]
    .sort((a, b) => b.headline_disagreement_prob - a.headline_disagreement_prob)
    .slice(0, 4);
  const topLuck = luckTable.slice(0, 4);
  const verifiedFinalsCount = finals.filter((f) => f.status === 'VERIFIED_FINAL').length;
  const pendingFinalsCount = finals.filter((f) => f.status !== 'VERIFIED_FINAL').length;

  return (
    <div className="space-y-6">
      {/* Executive Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            Executive Summary
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Rolling NBA quantitative research &amp; Kalshi Demo workspace &bull; December 16&ndash;19, 2026 slate
          </p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => onNavigate('canvas')}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-blue-700"
          >
            Open Kalshi Canvas <ArrowRight className="h-3.5 w-3.5" />
          </button>
          <button
            onClick={() => onNavigate('projections')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            View Projections
          </button>
        </div>
      </div>

      {/* Security Notice Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-900 dark:border-rose-900/70 dark:bg-rose-950/40 dark:text-rose-200">
        <div className="flex items-start gap-2.5">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-600 dark:text-rose-400" />
          <div>
            <span className="font-bold">Security Reminder (REV-001):</span> A Kalshi demo private key was pasted in chat earlier. No secret was written to this repository, GitHub Pages, or PRs (secret scan: 0 hits). Rotate that demo key in Kalshi Settings and store new keys only in GitHub Actions Secrets / local <code className="rounded bg-rose-100 px-1 dark:bg-rose-900">.env</code>.
          </div>
        </div>
        <button
          onClick={() => onNavigate('review')}
          className="shrink-0 font-semibold text-rose-700 underline hover:text-rose-900 dark:text-rose-300"
        >
          Review {reviewItems.items.length} flagged items
        </button>
      </div>

      {/* Top KPI Cards — Strict Surface Split */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">Projection Surface</span>
            <GateBadge tone="emerald">SAFE</GateBadge>
          </div>
          <div className="mt-2 font-mono text-2xl font-bold tabular-nums">{sc.total_slate_games} Games</div>
          <p className="mt-1 text-xs text-slate-500">
            {sc.dec16_games} tonight (Dec 16) &bull; Est A vs Est B disagreement headline first
          </p>
        </div>

        <div className="rounded-xl border border-amber-200 bg-amber-50/50 p-4 dark:border-amber-900/60 dark:bg-amber-950/20">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-amber-800 dark:text-amber-300">Bet Surface</span>
            <GateBadge tone="amber">
              <Lock className="mr-1 h-3 w-3" /> GATED
            </GateBadge>
          </div>
          <div className="mt-2 font-mono text-2xl font-bold tabular-nums text-amber-900 dark:text-amber-200">
            {sc.bets_unlocked_count} Unlocked
          </div>
          <p className="mt-1 text-xs text-amber-800/80 dark:text-amber-300/80">
            {sc.bets_gated_count} games held back until live books, logs &amp; sharp anchors clear
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">Measured 2026&ndash;27 HCA</span>
            <GateBadge tone="blue">PINNED</GateBadge>
          </div>
          <div className="mt-2 font-mono text-2xl font-bold tabular-nums">
            +{hca.pinned_hca_points.toFixed(2)} pts
          </div>
          <p className="mt-1 text-xs text-slate-500">
            {hca.home_wins}&ndash;{hca.home_losses} home ({(hca.measured_home_win_rate * 100).toFixed(2)}%) &mdash; far below +2.5&ndash;3.0 legacy prior
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">Ledger &amp; Finals</span>
            <GateBadge tone="emerald">
              <CheckCircle2 className="mr-1 h-3 w-3" /> VALID
            </GateBadge>
          </div>
          <div className="mt-2 font-mono text-2xl font-bold tabular-nums">{ledgerRoots.entry_count} Sealed</div>
          <p className="mt-1 text-xs text-slate-500">
            {verifiedFinalsCount} verified finals &bull; {pendingFinalsCount} pending ({finals.find((f) => f.status !== 'VERIFIED_FINAL')?.away}@{finals.find((f) => f.status !== 'VERIFIED_FINAL')?.home})
          </p>
        </div>
      </div>

      {/* Main Split Grid */}
      <div className="grid gap-6 lg:grid-cols-2">
        {/* Largest Model Disagreements Tonight */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-bold text-slate-900 dark:text-white">
                Biggest Dec 16 Model Disagreements (|Est A &minus; Est B|)
              </h2>
              <p className="text-xs text-slate-500">
                Headline uncertainty before secondary blended point estimate
              </p>
            </div>
            <button
              onClick={() => onNavigate('projections')}
              className="text-xs font-semibold text-blue-600 hover:underline dark:text-blue-400"
            >
              All 13 games &rarr;
            </button>
          </div>
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {wideDisagreements.map((g) => (
              <div key={g.nba_game_id} className="flex items-center justify-between py-2.5 text-xs">
                <div>
                  <div className="flex items-center gap-2 font-semibold text-slate-900 dark:text-white">
                    <span>{g.matchup}</span>
                    <span className="font-normal text-slate-500">{g.tip_et}</span>
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-500">
                    Eff {(g.est_a_efficiency_prob_home * 100).toFixed(1)}% vs SRS {(g.est_b_srs_prob_home * 100).toFixed(1)}% &bull; Poss&times;PPP {g.model_total_poss_ppp.toFixed(1)}
                    {g.dk_total !== null ? ` vs DK ${g.dk_total}` : ''}
                  </div>
                </div>
                <div className="text-right">
                  <GateBadge tone={g.headline_disagreement_prob >= 0.06 ? 'red' : 'amber'}>
                    &Delta; {(g.headline_disagreement_prob * 100).toFixed(1)}pp
                  </GateBadge>
                  <div className="mt-1">
                    <SourceLink url={g.source_url} label="NBA" />
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Luck Outliers & Injury Diff Highlights */}
        <div className="space-y-6">
          <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <TrendingUp className="h-4 w-4 text-amber-600" />
                <h2 className="text-sm font-bold text-slate-900 dark:text-white">
                  Luck Outliers (Actual vs Pythagorean W&ndash;L)
                </h2>
              </div>
              <span className="text-[11px] text-slate-500">Noise band: &plusmn;1.50 z</span>
            </div>
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              {topLuck.map((r) => (
                <div
                  key={r.abbr}
                  className={`rounded-lg border p-2.5 text-center ${
                    r.status !== 'IN_BAND'
                      ? 'border-rose-200 bg-rose-50 dark:border-rose-900/70 dark:bg-rose-950/30'
                      : 'border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-950/40'
                  }`}
                >
                  <div className="font-mono text-sm font-bold">{r.abbr}</div>
                  <div className="mt-0.5 text-[11px] text-slate-600 dark:text-slate-400">
                    {r.bref_record} vs {r.pyth_record}
                  </div>
                  <div
                    className={`mt-1 font-mono text-xs font-bold tabular-nums ${
                      r.status !== 'IN_BAND' ? 'text-rose-700 dark:text-rose-400' : 'text-slate-700 dark:text-slate-300'
                    }`}
                  >
                    z={r.luck_z >= 0 ? '+' : ''}
                    {r.luck_z.toFixed(2)}
                  </div>
                </div>
              ))}
            </div>
            <p className="mt-2.5 text-[11px] text-slate-500">
              PHI (+1.93 z, 18&ndash;9 actual vs 13&ndash;14 Pythagorean) is automatically excluded from the Bet surface until close-game luck regresses.
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <div className="mb-2 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 text-blue-600" />
                <h2 className="text-sm font-bold text-slate-900 dark:text-white">
                  Latest Injury PDF Diff ({injuryDiffLatest.metadata.current_revision_et})
                </h2>
              </div>
              <button
                onClick={() => onNavigate('injuries')}
                className="text-xs font-semibold text-blue-600 hover:underline dark:text-blue-400"
              >
                Full log &rarr;
              </button>
            </div>
            <div className="space-y-2 text-xs">
              {injuryDiffLatest.changes.slice(0, 4).map((c, idx) => (
                <div key={idx} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 dark:bg-slate-950/60">
                  <div>
                    <span className="font-semibold">{c.player}</span>{' '}
                    <span className="text-slate-500">({c.team} &bull; {c.matchup})</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <GateBadge tone={c.new_status === 'Out' ? 'red' : 'emerald'}>
                      {c.prev_status ? `${c.prev_status} → ` : 'Added: '}
                      {c.new_status}
                    </GateBadge>
                  </div>
                </div>
              ))}
            </div>
            <p className="mt-2 text-[11px] text-slate-500">
              Retrieved UTC: {runtimeStatus.injury_report_retrieved_utc} &bull; Next check: <code className="text-[10px]">nba-refresh.yml</code> every 6h.
            </p>
          </div>
        </div>
      </div>

      {/* Pipeline & Pre-registration Status Strip */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-slate-900 dark:text-white">
            Frozen Pre-Registered Strategies ({leaderboard.leaderboard.length})
          </h2>
          <span className="text-xs text-slate-500">
            Real settled OOS trades: <strong className="font-mono">0</strong> (zero fabricated backtest PnL)
          </span>
        </div>
        <div className="grid gap-3 md:grid-cols-5">
          {leaderboard.leaderboard.map((s) => (
            <button
              key={s.strategy_id}
              onClick={() => onNavigate('strategies')}
              className="rounded-lg border border-slate-200 p-3 text-left transition hover:border-blue-400 hover:bg-blue-50/30 dark:border-slate-800 dark:hover:border-blue-700"
            >
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs font-bold text-blue-700 dark:text-blue-400">
                  #{s.rank} {s.strategy_id.split('_')[0]}
                </span>
                <span className="text-[10px] font-semibold uppercase text-slate-500">{s.category}</span>
              </div>
              <div className="mt-1 line-clamp-2 text-xs font-semibold text-slate-800 dark:text-slate-200">
                {s.title}
              </div>
              <div className="mt-2 font-mono text-[10px] text-slate-500">
                BE (taker): {(s.breakeven_edge_taker_at_50c * 100).toFixed(2)}% &bull; {s.status.replace('GATED_', '')}
              </div>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
