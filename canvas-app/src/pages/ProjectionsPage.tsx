import { useMemo, useState } from 'react';
import { Download } from 'lucide-react';
import { modelOutputs, projections } from '../data';
import { GateBadge } from '../components/GateBadge';
import { SourceLink } from '../components/SourceLink';
import { exportCsv } from '../utils/kalshiMath';

export function ProjectionsPage() {
  const dates = useMemo(() => Array.from(new Set(projections.map((p) => p.date))).sort(), []);
  const [dateFilter, setDateFilter] = useState<string>('2026-12-16');
  const [onlyWide, setOnlyWide] = useState(false);

  const rows = useMemo(
    () =>
      projections
        .filter((p) => (dateFilter === 'ALL' ? true : p.date === dateFilter))
        .filter((p) => (!onlyWide ? true : p.headline_disagreement_prob >= 0.06))
        .sort((a, b) => a.date.localeCompare(b.date) || b.headline_disagreement_prob - a.headline_disagreement_prob),
    [dateFilter, onlyWide],
  );

  const handleExport = () => {
    exportCsv(
      `zencoryx2_projections_${dateFilter}.csv`,
      [
        'date',
        'matchup',
        'nba_game_id',
        'headline_disagreement_prob',
        'confidence_tier',
        'est_a_eff_prob_home',
        'est_b_srs_prob_home',
        'secondary_blended_prob_home',
        'model_total_poss_ppp',
        'naive_ppg_total',
        'dk_home_spread',
        'dk_total',
        'away_b2b',
        'away_travel_mi',
        'home_luck_z',
        'away_luck_z',
        'bet_surface_status',
        'source_url',
      ],
      rows.map((r) => [
        r.date,
        r.matchup,
        r.nba_game_id,
        r.headline_disagreement_prob,
        r.confidence_tier,
        r.est_a_efficiency_prob_home,
        r.est_b_srs_prob_home,
        r.secondary_blended_prob_home,
        r.model_total_poss_ppp,
        r.comparison_naive_ppg_total,
        r.dk_home_spread,
        r.dk_total,
        r.away_rest_ctx.is_b2b,
        r.away_rest_ctx.travel_miles,
        r.home_luck_z,
        r.away_luck_z,
        r.bet_surface_status,
        r.source_url,
      ]),
    );
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold tracking-tight">Projections Surface</h1>
            <GateBadge tone="emerald">SAFE TO PUBLISH</GateBadge>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Independent estimates separated from the gated Bet surface. Disagreement <strong className="font-mono">|Est A &minus; Est B|</strong> leads every row; blended point estimate is secondary. Pinned HCA: <strong>+{modelOutputs.pinned_hca.pinned_hca_points.toFixed(2)} pts</strong> ({(modelOutputs.pinned_hca.measured_home_win_rate * 100).toFixed(2)}% measured home win rate).
          </p>
        </div>
        <button
          onClick={handleExport}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
        >
          <Download className="h-3.5 w-3.5" /> Export CSV
        </button>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-slate-900">
        <div className="flex flex-wrap gap-1.5">
          <button
            onClick={() => setDateFilter('ALL')}
            className={`rounded-md px-2.5 py-1 text-xs font-semibold ${dateFilter === 'ALL' ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300'}`}
          >
            All Slate ({projections.length})
          </button>
          {dates.map((d) => (
            <button
              key={d}
              onClick={() => setDateFilter(d)}
              className={`rounded-md px-2.5 py-1 font-mono text-xs font-semibold ${dateFilter === d ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300'}`}
            >
              {d.slice(5)}
            </button>
          ))}
        </div>
        <label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-600 dark:text-slate-300">
          <input type="checkbox" checked={onlyWide} onChange={(e) => setOnlyWide(e.target.checked)} className="rounded" />
          Wide Disagreement Only (&ge; 6.0 pp)
        </label>
      </div>

      {/* Table */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:border-slate-800 dark:bg-slate-950">
              <tr>
                <th className="px-3 py-2.5">Matchup / Date</th>
                <th className="px-3 py-2.5">Headline |Est A&minus;B|</th>
                <th className="px-3 py-2.5 text-right">Est A (Eff) / Est B (SRS)</th>
                <th className="px-3 py-2.5 text-right">Blended (Sec.)</th>
                <th className="px-3 py-2.5 text-right">Poss&times;PPP Total (vs PPG)</th>
                <th className="px-3 py-2.5 text-right">DK Line / Total</th>
                <th className="px-3 py-2.5">Away Rest / Travel</th>
                <th className="px-3 py-2.5">Luck / Anchor</th>
                <th className="px-3 py-2.5">Sources</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {rows.map((r) => (
                <tr key={r.nba_game_id} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40">
                  <td className="px-3 py-2.5">
                    <div className="font-bold text-slate-900 dark:text-white">{r.matchup}</div>
                    <div className="font-mono text-[10px] text-slate-500">{r.date} &bull; {r.tip_et}</div>
                    <div className="text-[10px] text-slate-400">{r.nba_game_id}</div>
                  </td>
                  <td className="px-3 py-2.5">
                    <GateBadge tone={r.confidence_tier === 'HIGH_AGREEMENT' ? 'emerald' : r.confidence_tier === 'MODERATE_AGREEMENT' ? 'amber' : 'red'}>
                      &Delta; {(r.headline_disagreement_prob * 100).toFixed(1)} pp
                    </GateBadge>
                    <div className="mt-0.5 text-[10px] text-slate-500">{r.confidence_tier.replace(/_/g, ' ')}</div>
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                    <div>{(r.est_a_efficiency_prob_home * 100).toFixed(1)}% / {(r.est_b_srs_prob_home * 100).toFixed(1)}%</div>
                    <div className="text-[10px] text-slate-500">4F diag {r.four_factors_diag_diff >= 0 ? '+' : ''}{r.four_factors_diag_diff.toFixed(1)}</div>
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                    <div className="font-bold">{r.home} {(r.secondary_blended_prob_home * 100).toFixed(1)}%</div>
                    <div className="text-[10px] text-slate-500">{r.secondary_blended_margin_home >= 0 ? '+' : ''}{r.secondary_blended_margin_home.toFixed(1)} pts</div>
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                    <div className="font-semibold">{r.model_total_poss_ppp.toFixed(1)}</div>
                    <div className="text-[10px] text-slate-500">
                      {r.expected_possessions.toFixed(1)}p &bull; PPG {r.comparison_naive_ppg_total.toFixed(1)}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                    {r.dk_home_spread !== null ? (
                      <>
                        <div>{r.home} {r.dk_home_spread > 0 ? `+${r.dk_home_spread}` : r.dk_home_spread}</div>
                        <div className="text-[10px] text-slate-500">O/U {r.dk_total}</div>
                      </>
                    ) : (
                      <span className="text-[10px] text-slate-400">Pending line</span>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-[11px]">
                    {r.away_rest_ctx.rest_days !== null ? (
                      <div>
                        <span className={r.away_rest_ctx.is_b2b ? 'font-bold text-rose-700 dark:text-rose-400' : ''}>
                          {r.away_rest_ctx.is_b2b ? 'B2B (0d)' : `${r.away_rest_ctx.rest_days}d rest`}
                        </span>
                        <div className="font-mono text-[10px] text-slate-500">
                          {r.away_rest_ctx.travel_miles !== null ? `${r.away_rest_ctx.travel_miles} mi` : '—'}
                          {r.away_rest_ctx.prev_venue ? ` from ${r.away_rest_ctx.prev_venue}` : ''}
                        </div>
                      </div>
                    ) : (
                      <span className="text-[10px] text-slate-400">{r.away_rest_ctx.context_flag}</span>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-[11px]">
                    {r.luck_gate_excluded ? (
                      <GateBadge tone="red">LUCK EXCL</GateBadge>
                    ) : (
                      <span className="text-slate-600 dark:text-slate-400">In-band</span>
                    )}
                    <div className="mt-0.5 text-[10px] text-slate-400">
                      w=unverified (N=0)
                    </div>
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="flex flex-col gap-1">
                      <SourceLink url={r.source_url} label="NBA" />
                      {r.kalshi_url && <SourceLink url={r.kalshi_url} label="Kalshi" />}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
