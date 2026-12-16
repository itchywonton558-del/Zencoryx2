import { CheckCircle2, ShieldCheck, AlertTriangle } from 'lucide-react';
import { finals, ledgerEntries, ledgerRoots } from '../data';
import { GateBadge } from '../components/GateBadge';
import { SourceLink } from '../components/SourceLink';

export function LedgerPage() {
  return (
    <div className="space-y-6">
      <div>
        <div className="flex items-center gap-2">
          <h1 className="text-2xl font-bold tracking-tight">Tamper-Evident Ledger &amp; Verified Finals</h1>
          <GateBadge tone={ledgerRoots.valid ? 'emerald' : 'red'}>
            <CheckCircle2 className="mr-1 h-3 w-3" /> {ledgerRoots.valid ? 'CHAIN VALID' : 'BROKEN'}
          </GateBadge>
        </div>
        <p className="mt-1 text-xs text-slate-500">
          Append-only SHA-256 hash chain sealed prior to tip-off. Any 1-byte edit breaks verification in CI &amp; <code className="text-[11px]">validate_gates.py</code>.
        </p>
      </div>

      {/* Chain Tip Card */}
      <div className="grid gap-4 md:grid-cols-3">
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4 dark:border-emerald-900 dark:bg-emerald-950/20">
          <div className="text-[11px] font-semibold uppercase text-emerald-800 dark:text-emerald-300">Entries Sealed</div>
          <div className="mt-1 font-mono text-2xl font-bold tabular-nums">{ledgerRoots.entry_count}</div>
          <div className="mt-1 text-[11px] text-emerald-700 dark:text-emerald-400">13 Dec 16 pre-tip + 1 Dec 14 case study</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 md:col-span-2 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center gap-2 text-[11px] font-semibold uppercase text-slate-500">
            <ShieldCheck className="h-4 w-4 text-blue-600" /> Latest SHA-256 Chain Tip Root
          </div>
          <div className="mt-2 break-all rounded bg-slate-100 p-2 font-mono text-xs text-slate-800 dark:bg-slate-950 dark:text-slate-200">
            {ledgerRoots.chain_tip_hash}
          </div>
          <div className="mt-1 text-[11px] text-slate-500">Verified UTC: {ledgerRoots.verified_at_utc}</div>
        </div>
      </div>

      {/* Ledger Table */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="border-b border-slate-200 px-4 py-3 text-sm font-bold dark:border-slate-800">
          Sealed Commitments (<code className="font-mono text-xs">data/ledger.jsonl</code>)
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[10px] uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
              <tr>
                <th className="px-3 py-2">#</th>
                <th className="px-3 py-2">Event Type</th>
                <th className="px-3 py-2">Matchup / Date</th>
                <th className="px-3 py-2">Surface</th>
                <th className="px-3 py-2 text-right">Disagr. / Blend / Total</th>
                <th className="px-3 py-2">Entry Hash</th>
                <th className="px-3 py-2">Source</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {ledgerEntries.map((e) => (
                <tr key={e.seq}>
                  <td className="px-3 py-2 font-mono">{e.seq}</td>
                  <td className="px-3 py-2">
                    <GateBadge tone={e.event_type === 'PRE_TIP_COMMIT' ? 'blue' : e.event_type === 'RETROSPECTIVE_CASE_STUDY' ? 'purple' : 'emerald'}>
                      {e.event_type}
                    </GateBadge>
                  </td>
                  <td className="px-3 py-2">
                    <div className="font-bold">{e.matchup}</div>
                    <div className="font-mono text-[10px] text-slate-500">{e.date} &bull; {e.nba_game_id}</div>
                  </td>
                  <td className="px-3 py-2 font-mono text-[11px]">{e.surface}</td>
                  <td className="px-3 py-2 text-right font-mono tabular-nums">
                    {e.event_type === 'PRE_TIP_COMMIT' ? (
                      <>
                        &Delta; {((e.headline_disagreement_prob ?? 0) * 100).toFixed(1)}pp &bull; {((e.secondary_blended_prob_home ?? 0) * 100).toFixed(1)}% &bull; {e.model_total_poss_ppp?.toFixed(1)}
                      </>
                    ) : (
                      <span>{e.official_final ?? e.outcome ?? '—'}</span>
                    )}
                  </td>
                  <td className="px-3 py-2 font-mono text-[10px] text-slate-500">{e.entry_hash.slice(0, 14)}&hellip;</td>
                  <td className="px-3 py-2"><SourceLink url={e.source_url} label="Ref" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Finals & Quarter Scores */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3 dark:border-slate-800">
          <h2 className="text-sm font-bold">Official Finals &amp; Quarter-Score Checksums ({finals.length})</h2>
          <span className="inline-flex items-center gap-1 text-[11px] text-amber-700 dark:text-amber-400">
            <AlertTriangle className="h-3.5 w-3.5" /> Pending games strictly excluded from settlement
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[10px] uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
              <tr>
                <th className="px-3 py-2">Date</th>
                <th className="px-3 py-2">Matchup</th>
                <th className="px-3 py-2 text-right">Final</th>
                <th className="px-3 py-2">Quarters (A / H)</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Note</th>
                <th className="px-3 py-2">Sources</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {finals.map((f) => (
                <tr key={f.nba_game_id}>
                  <td className="px-3 py-2 font-mono text-[11px]">{f.date}</td>
                  <td className="px-3 py-2 font-bold">{f.away} @ {f.home}</td>
                  <td className="px-3 py-2 text-right font-mono font-bold tabular-nums">
                    {f.away_score !== null ? `${f.away_score}–${f.home_score}` : 'Pending'}
                  </td>
                  <td className="px-3 py-2 font-mono text-[10px] text-slate-500">
                    {f.away_q && f.home_q ? `${f.away_q.join('/')}  vs  ${f.home_q.join('/')}` : '—'}
                  </td>
                  <td className="px-3 py-2">
                    <GateBadge tone={f.status === 'VERIFIED_FINAL' ? 'emerald' : 'amber'}>
                      {f.status}
                    </GateBadge>
                  </td>
                  <td className="max-w-xs px-3 py-2 text-[11px] text-slate-500">{f.kalshi_pregame_note || '—'}</td>
                  <td className="px-3 py-2">
                    <div className="flex gap-2">
                      <SourceLink url={f.source_url} label="Official" />
                      {f.kalshi_url && <SourceLink url={f.kalshi_url} label="Kalshi" />}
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
