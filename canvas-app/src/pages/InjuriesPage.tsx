import { Activity, FileText } from 'lucide-react';
import { injuryCurr, injuryDiffLatest, playerLogs, rotationShares } from '../data';
import { GateBadge } from '../components/GateBadge';
import { SourceLink } from '../components/SourceLink';

export function InjuriesPage() {
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Injury Reports, Diffs &amp; Game-Flow</h1>
        <p className="mt-1 text-xs text-slate-500">
          Timestamped official NBA injury PDFs, consecutive PDF-to-PDF diffs, and verified Dec 15 SAS@CLE top-8 minute redistribution.
        </p>
      </div>

      {/* Revision + Retrieval Timestamp Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-blue-200 bg-blue-50/70 px-4 py-3 text-xs text-blue-950 dark:border-blue-900/70 dark:bg-blue-950/30 dark:text-blue-200">
        <div className="flex items-start gap-2.5">
          <FileText className="mt-0.5 h-4 w-4 shrink-0 text-blue-600 dark:text-blue-400" />
          <div>
            <strong>PDF Revision:</strong> {injuryCurr.metadata.revision_time_et} &bull;{' '}
            <strong>Retrieved UTC:</strong> <code className="font-mono">{injuryCurr.metadata.retrieved_at_utc}</code>
            <div className="mt-0.5 text-[11px] opacity-85">
              Baseline comparison: {injuryDiffLatest.metadata.previous_revision_et} &rarr; {injuryDiffLatest.metadata.current_revision_et}. Note: No 2026-12-16 morning PDF indexed yet at snapshot time; SAS entry for Dec 16 SAS@TOR remained <em>NOT YET SUBMITTED</em>.
            </div>
          </div>
        </div>
        <SourceLink url={injuryCurr.metadata.source_pdf_url} label="Official PDF" />
      </div>

      {/* Diff Log */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3 dark:border-slate-800">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-rose-600" />
            <h2 className="text-sm font-bold">PDF-to-PDF Status Diff ({injuryDiffLatest.changes.length} changes)</h2>
          </div>
          <span className="text-[11px] text-slate-500">06:00 PM &rarr; 10:30 PM ET</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[10px] uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
              <tr>
                <th className="px-3 py-2">Change</th>
                <th className="px-3 py-2">Player (Team)</th>
                <th className="px-3 py-2">Matchup</th>
                <th className="px-3 py-2">Prev &rarr; New</th>
                <th className="px-3 py-2">Severity &amp; Game-Flow Impact</th>
                <th className="px-3 py-2">Source</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {injuryDiffLatest.changes.map((c, idx) => (
                <tr key={idx}>
                  <td className="px-3 py-2.5"><GateBadge tone={c.change_type === 'STATUS_CHANGED' ? 'amber' : 'blue'}>{c.change_type}</GateBadge></td>
                  <td className="px-3 py-2.5 font-semibold">{c.player} <span className="text-slate-500">({c.team})</span></td>
                  <td className="px-3 py-2.5 font-mono text-[11px]">{c.matchup}</td>
                  <td className="px-3 py-2.5">
                    <GateBadge tone={c.new_status === 'Out' ? 'red' : 'emerald'}>
                      {c.prev_status ? `${c.prev_status} → ` : ''}{c.new_status}
                    </GateBadge>
                  </td>
                  <td className="px-3 py-2.5 text-slate-600 dark:text-slate-300">
                    <div>{c.game_flow_note}</div>
                    <div className="text-[10px] text-slate-400">Severity: {c.severity}</div>
                  </td>
                  <td className="px-3 py-2.5"><SourceLink url={c.source_url} label="PDF" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Rotation Minutes Share (SAS & CLE Verified) */}
      <div className="grid gap-4 lg:grid-cols-2">
        {rotationShares.verified_snapshots.map((info) => (
          <div key={info.team} className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <div className="mb-2 flex items-center justify-between">
              <h3 className="text-sm font-bold">{info.team} Top-8 Minute Shares ({info.date})</h3>
              <SourceLink url={info.source_url} label="Box Score" />
            </div>
            <div className="space-y-1.5">
              {info.top8_minutes.map((p) => (
                <div key={p.player} className="flex items-center gap-2 text-xs">
                  <span className="w-36 truncate font-medium">{p.player}</span>
                  <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                    <div
                      className="h-full rounded-full bg-blue-600"
                      style={{ width: `${Math.min(100, p.share_pct * 5.5)}%` }}
                    />
                  </div>
                  <span className="w-24 text-right font-mono text-[11px] tabular-nums text-slate-600 dark:text-slate-300">
                    {p.min.toFixed(1)}m ({p.share_pct.toFixed(1)}%)
                  </span>
                </div>
              ))}
            </div>
            <p className="mt-2.5 text-[11px] text-slate-500">{info.game_flow_impact}</p>
          </div>
        ))}
      </div>

      {/* Player Box Logs Sample */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3 dark:border-slate-800">
          <div>
            <h3 className="text-sm font-bold">Verified Dec 15 SAS @ CLE Player Box Logs ({playerLogs.logs.length})</h3>
            <p className="text-[11px] text-slate-500">Full 2026&ndash;27 season logs for other 28 teams remain UNVERIFIED until Actions ingester runs.</p>
          </div>
          <SourceLink url={playerLogs.metadata.source_url} label="NBA Box Score" />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[10px] uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
              <tr>
                <th className="px-3 py-2">Team</th>
                <th className="px-3 py-2">Player</th>
                <th className="px-3 py-2 text-right">MIN</th>
                <th className="px-3 py-2 text-right">PTS</th>
                <th className="px-3 py-2 text-right">REB</th>
                <th className="px-3 py-2 text-right">AST</th>
                <th className="px-3 py-2 text-right">STL</th>
                <th className="px-3 py-2 text-right">BLK</th>
                <th className="px-3 py-2 text-right">TOV</th>
                <th className="px-3 py-2 text-right">+/-</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 font-mono tabular-nums dark:divide-slate-800">
              {playerLogs.logs.map((r, idx) => (
                <tr key={idx}>
                  <td className="px-3 py-2 font-bold">{r.team}</td>
                  <td className="px-3 py-2 font-sans font-medium">{r.player}</td>
                  <td className="px-3 py-2 text-right">{r.minutes}</td>
                  <td className="px-3 py-2 text-right font-bold">{r.pts}</td>
                  <td className="px-3 py-2 text-right">{r.reb}</td>
                  <td className="px-3 py-2 text-right">{r.ast}</td>
                  <td className="px-3 py-2 text-right">{r.stl}</td>
                  <td className="px-3 py-2 text-right">{r.blk}</td>
                  <td className="px-3 py-2 text-right">{r.tov}</td>
                  <td className={`px-3 py-2 text-right ${r.plus_minus > 0 ? 'text-emerald-700 dark:text-emerald-400' : r.plus_minus < 0 ? 'text-rose-700 dark:text-rose-400' : ''}`}>
                    {r.plus_minus > 0 ? `+${r.plus_minus}` : r.plus_minus}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Dec 16 Injury Report Snapshot */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3 dark:border-slate-800">
          <h3 className="text-sm font-bold">Archived 10:30 PM ET PDF Entries ({injuryCurr.entries.length} parsed rows)</h3>
          <GateBadge tone="amber">PARTIAL CHUNK (Dec 16 SAS PENDING)</GateBadge>
        </div>
        <div className="max-h-72 overflow-y-auto overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 border-b border-slate-200 bg-slate-50 text-[10px] uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
              <tr>
                <th className="px-3 py-2">Date / Matchup</th>
                <th className="px-3 py-2">Team</th>
                <th className="px-3 py-2">Player</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Reason</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {injuryCurr.entries.map((e, i) => (
                <tr key={i}>
                  <td className="px-3 py-1.5 font-mono text-[11px]">{e.game_date.slice(5)} {e.matchup}</td>
                  <td className="px-3 py-1.5 font-bold">{e.team}</td>
                  <td className="px-3 py-1.5">{e.player}</td>
                  <td className="px-3 py-1.5">
                    <GateBadge tone={e.status === 'Out' ? 'red' : e.status === 'Available' || e.status === 'Probable' ? 'emerald' : e.status === 'Pending' ? 'amber' : 'slate'}>
                      {e.status}
                    </GateBadge>
                  </td>
                  <td className="px-3 py-1.5 text-slate-500">{e.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
