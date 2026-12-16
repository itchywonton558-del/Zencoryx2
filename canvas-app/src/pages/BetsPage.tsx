import { Lock, ShieldX, CheckSquare } from 'lucide-react';
import { gatedBets, modelOutputs } from '../data';
import { GateBadge } from '../components/GateBadge';
import { SourceLink } from '../components/SourceLink';

export function BetsPage() {
  const dec16Bets = gatedBets.filter((b) => b.date === '2026-12-16');
  const gateDescriptions: Record<string, string> = {
    LUCK_OUTLIER_EXCLUDED: 'Team sits outside ±1.50 Pythagorean luck z-score noise band (PHI z=+1.93).',
    MISSING_LIVE_KALSHI_ORDERBOOK: 'Sandbox egress blocks live bid-only orderbook fetch (no executable ask/slippage depth).',
    MISSING_SEASON_PLAYER_LOGS: 'Full 2026-27 season player usage/efficiency logs not yet ingested (only Dec 15 SAS@CLE verified).',
    MISSING_SHARP_MARKET_ANCHOR_CALIBRATION: 'Market blend weight w has not yet been calibrated out-of-sample (0 settled games).',
    UNEXPANDED_INJURY_REPORT_OR_PENDING_TEAM: 'Official NBA injury report PDF for Dec 16 game-day slot or team filing is still pending.',
    MODEL_DISAGREEMENT_TOO_WIDE: '|Est A − Est B| exceeds the S1 pre-registered 6.0 pp maximum uncertainty threshold.',
  };

  const gateCounts = dec16Bets.reduce<Record<string, number>>((acc, b) => {
    b.blocking_gates.forEach((g) => {
      acc[g] = (acc[g] || 0) + 1;
    });
    return acc;
  }, {});

  return (
    <div className="space-y-5">
      <div>
        <div className="flex items-center gap-2">
          <h1 className="text-2xl font-bold tracking-tight">Bet Surface (Execution Gated)</h1>
          <GateBadge tone="amber">
            <Lock className="mr-1 h-3 w-3" /> {modelOutputs.summary_counts.bets_unlocked_count} PUBLISHED
          </GateBadge>
        </div>
        <p className="mt-1 text-xs text-slate-500">
          Physically and visually separated from Projections. Zero picks are published or traded while any provenance, luck, injury, or order-book gate fails.
        </p>
      </div>

      {/* Hard Refusal Notice */}
      <div className="rounded-xl border border-amber-300 bg-amber-50 p-5 text-amber-950 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
        <div className="flex items-start gap-3">
          <ShieldX className="mt-0.5 h-5 w-5 shrink-0 text-amber-700 dark:text-amber-400" />
          <div>
            <h2 className="text-sm font-bold">Bet Execution Refused &mdash; Integrity Gates Active</h2>
            <p className="mt-1 text-xs leading-relaxed">
              Zencoryx2 refuses to sneak gated picks into the public dashboard or automated Kalshi bot. Every single one of the {modelOutputs.summary_counts.total_slate_games} slate games is currently tagged <code className="rounded bg-amber-200/70 px-1 dark:bg-amber-900">GATED_NO_PUBLISH</code>. When <code className="rounded bg-amber-200/70 px-1 dark:bg-amber-900">nba-refresh.yml</code> and <code className="rounded bg-amber-200/70 px-1 dark:bg-amber-900">kalshi-demo-bot.yml</code> populate live order books, Dec 16 injury PDFs, season player logs, and &ge;30 settled OOS finals, eligible picks unlock automatically.
            </p>
          </div>
        </div>
      </div>

      {/* Gate Tally */}
      <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
        {Object.entries(gateCounts).map(([code, cnt]) => (
          <div key={code} className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-[11px] font-bold text-rose-700 dark:text-rose-400">{code}</span>
              <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs font-bold dark:bg-slate-800">
                {cnt}/{dec16Bets.length}
              </span>
            </div>
            <p className="mt-1.5 text-xs text-slate-600 dark:text-slate-400">
              {gateDescriptions[code] || 'Pre-execution gate requirement not yet satisfied.'}
            </p>
          </div>
        ))}
      </div>

      {/* Pre-Unlock Checklist */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <div className="mb-3 flex items-center gap-2">
          <CheckSquare className="h-4 w-4 text-blue-600" />
          <h3 className="text-sm font-bold">Checklist to Unlock Demo Bet Execution</h3>
        </div>
        <ol className="list-inside list-decimal space-y-1.5 text-xs text-slate-700 dark:text-slate-300">
          <li>Rotate the pasted Kalshi Demo API key &amp; store new credentials in GitHub Actions Secrets (<code className="text-[11px]">KALSHI_API_KEY_ID</code>, <code className="text-[11px]">KALSHI_PRIVATE_KEY</code>).</li>
          <li>Let <code className="text-[11px]">nba-refresh.yml</code> ingest official Dec 16+ injury report PDFs and full 2026&ndash;27 player box-score logs.</li>
          <li>Fetch live Kalshi Demo bid-only order books so implied YES asks, depth, and exact July 7, 2026 fees drive sizing.</li>
          <li>Accumulate N &ge; 30 sealed &amp; settled OOS finals in <code className="text-[11px]">data/ledger.jsonl</code> to calibrate market anchor weight <em>w</em> and parlay correlation <em>&rho;</em>.</li>
          <li>Flip repository variable <code className="text-[11px]">KALSHI_ENABLE_DEMO_TRADING=true</code> (strictly demo host only).</li>
        </ol>
      </div>

      {/* Dec 16 Gated Audit Table */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="border-b border-slate-200 px-4 py-3 text-xs font-bold dark:border-slate-800">
          Dec 16 Gated Games Audit ({dec16Bets.length})
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[10px] uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
              <tr>
                <th className="px-3 py-2">Matchup</th>
                <th className="px-3 py-2">Kalshi Event</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Blocking Gates</th>
                <th className="px-3 py-2">Source</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {dec16Bets.map((b) => (
                <tr key={b.nba_game_id}>
                  <td className="px-3 py-2.5 font-bold">{b.matchup}</td>
                  <td className="px-3 py-2.5 font-mono text-[11px] text-slate-500">{b.kalshi_event_ticker}</td>
                  <td className="px-3 py-2.5"><GateBadge tone="amber">{b.status}</GateBadge></td>
                  <td className="px-3 py-2.5">
                    <div className="flex flex-wrap gap-1">
                      {b.blocking_gates.map((g) => (
                        <span key={g} className="rounded bg-rose-50 px-1.5 py-0.5 font-mono text-[10px] text-rose-700 ring-1 ring-rose-200 dark:bg-rose-950/50 dark:text-rose-300 dark:ring-rose-900">
                          {g}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="px-3 py-2.5"><SourceLink url={b.source_url} label="NBA" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
