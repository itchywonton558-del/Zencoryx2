import { useState } from 'react';
import { ShieldCheck, Calculator } from 'lucide-react';
import { leaderboard } from '../data';
import { calculateKalshiFee, copulaJointProb } from '../utils/kalshiMath';
import { GateBadge } from '../components/GateBadge';
import { SourceLink } from '../components/SourceLink';

export function StrategiesPage() {
  const [p1, setP1] = useState(0.55);
  const [p2, setP2] = useState(0.48);
  const [rho, setRho] = useState(0.35);

  const parlay = copulaJointProb(p1, p2, rho);
  const feeKxmveMaker = calculateKalshiFee(parlay.correlated, 100, 'maker', 'KXMVE');
  const feeKxmveTaker = calculateKalshiFee(parlay.correlated, 100, 'taker', 'KXMVE');

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Strategies, Pre-Registrations &amp; Parlay Lab</h1>
        <p className="mt-1 text-xs text-slate-500">
          All 5 strategies are frozen with SHA-256 hashes before the first executed trade. Zero fabricated PnL: real settled OOS trades = <strong>0</strong>.
        </p>
      </div>

      {/* Leaderboard */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3 dark:border-slate-800">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-blue-600" />
            <h2 className="text-sm font-bold">Strategy Leaderboard (Readiness &amp; Structural Rigor)</h2>
          </div>
          <span className="font-mono text-[11px] text-slate-500">
            Bankroll: ${leaderboard.starting_demo_bankroll_usd.toFixed(0)} &bull; Deployed: ${leaderboard.deployed_capital_usd.toFixed(2)} &bull; Realized PnL: Pending
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[10px] uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
              <tr>
                <th className="px-3 py-2.5">Rank / Strategy</th>
                <th className="px-3 py-2.5">Cat.</th>
                <th className="px-3 py-2.5 text-right">Real OOS Trades / PnL</th>
                <th className="px-3 py-2.5 text-right">BE Edge @50&cent; (Taker / Maker)</th>
                <th className="px-3 py-2.5 text-right">Dec 16 Cands</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5">Pre-Reg SHA-256</th>
                <th className="px-3 py-2.5">Critique</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {leaderboard.leaderboard.map((s) => (
                <tr key={s.strategy_id}>
                  <td className="px-3 py-3">
                    <div className="font-bold text-slate-900 dark:text-white">#{s.rank} {s.title}</div>
                    <div className="font-mono text-[10px] text-slate-400">{s.strategy_id}</div>
                  </td>
                  <td className="px-3 py-3"><GateBadge tone={s.category === 'parlay' ? 'purple' : s.category === 'prop' ? 'blue' : 'slate'}>{s.category}</GateBadge></td>
                  <td className="px-3 py-3 text-right font-mono tabular-nums">
                    <div>{s.real_settled_trades} trades</div>
                    <div className="text-[10px] text-slate-400">PnL: Unverified / 0</div>
                  </td>
                  <td className="px-3 py-3 text-right font-mono tabular-nums">
                    {(s.breakeven_edge_taker_at_50c * 100).toFixed(2)}% / {(s.breakeven_edge_maker_at_50c * 100).toFixed(2)}%
                  </td>
                  <td className="px-3 py-3 text-right font-mono font-bold tabular-nums">{s.eligible_dec16_candidates}</td>
                  <td className="px-3 py-3"><GateBadge tone="amber">{s.status.replace('GATED_', '')}</GateBadge></td>
                  <td className="px-3 py-3 font-mono text-[10px] text-slate-500">{s.prereg_sha256.slice(0, 12)}&hellip;</td>
                  <td className="max-w-xs px-3 py-3 text-[11px] leading-snug text-slate-600 dark:text-slate-400">
                    {s.robustness_critique}
                    <div className="mt-1"><SourceLink url={s.source_url} label="Ref" /></div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Correlated Parlay Copula Lab */}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <div className="mb-3 flex items-center gap-2">
            <Calculator className="h-4 w-4 text-violet-600" />
            <h3 className="text-sm font-bold">Interactive Correlated Parlay Lab (S5 Gaussian Copula)</h3>
          </div>
          <p className="mb-4 text-xs text-slate-500">
            Naive multiplication (<code className="font-mono">p₁ &times; p₂</code>) misprices same-game NBA parlays when scoring, pace, or blowout risk correlates legs. Remember <code className="font-mono">KXMVE</code> maker fees use multiplier <strong>M=2</strong>.
          </p>
          <div className="space-y-3 text-xs">
            <div>
              <div className="mb-1 flex justify-between font-medium"><span>Leg 1 Probability (p₁)</span><span className="font-mono font-bold">{(p1 * 100).toFixed(0)}%</span></div>
              <input type="range" min="0.10" max="0.90" step="0.01" value={p1} onChange={(e) => setP1(Number(e.target.value))} className="w-full" />
            </div>
            <div>
              <div className="mb-1 flex justify-between font-medium"><span>Leg 2 Probability (p₂)</span><span className="font-mono font-bold">{(p2 * 100).toFixed(0)}%</span></div>
              <input type="range" min="0.10" max="0.90" step="0.01" value={p2} onChange={(e) => setP2(Number(e.target.value))} className="w-full" />
            </div>
            <div>
              <div className="mb-1 flex justify-between font-medium"><span>Empirical Correlation (&rho;)</span><span className="font-mono font-bold">{rho >= 0 ? '+' : ''}{rho.toFixed(2)}</span></div>
              <input type="range" min="-0.80" max="0.80" step="0.05" value={rho} onChange={(e) => setRho(Number(e.target.value))} className="w-full" />
            </div>
          </div>
          <div className="mt-4 grid grid-cols-3 gap-2 font-mono text-xs tabular-nums">
            <div className="rounded-lg bg-slate-100 p-2.5 text-center dark:bg-slate-950">
              <div className="text-[10px] font-sans uppercase text-slate-500">Naive (p₁&times;p₂)</div>
              <div className="mt-1 text-base font-bold">{(parlay.naive * 100).toFixed(2)}%</div>
            </div>
            <div className="rounded-lg bg-violet-50 p-2.5 text-center ring-1 ring-violet-200 dark:bg-violet-950/40 dark:ring-violet-800">
              <div className="text-[10px] font-sans uppercase text-violet-700 dark:text-violet-300">Copula Joint</div>
              <div className="mt-1 text-base font-bold text-violet-800 dark:text-violet-200">{(parlay.correlated * 100).toFixed(2)}%</div>
            </div>
            <div className="rounded-lg bg-slate-100 p-2.5 text-center dark:bg-slate-950">
              <div className="text-[10px] font-sans uppercase text-slate-500">Mispricing Lift</div>
              <div className={`mt-1 text-base font-bold ${parlay.lift >= 0 ? 'text-emerald-700 dark:text-emerald-400' : 'text-rose-700 dark:text-rose-400'}`}>
                {parlay.lift >= 0 ? '+' : ''}{(parlay.lift * 100).toFixed(2)}pp
              </div>
            </div>
          </div>
          <p className="mt-3 text-[11px] text-slate-500">
            At fair price ${(parlay.correlated).toFixed(2)} (100 cts KXMVE): Maker(M=2) fee = <strong>${feeKxmveMaker.toFixed(2)}</strong> &bull; Taker(M=1) fee = <strong>${feeKxmveTaker.toFixed(2)}</strong>.
          </p>
        </div>

        {/* Fee Drag Benchmarks */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h3 className="text-sm font-bold">July 7, 2026 Fee Drag Benchmarks (C=100 @ $0.50)</h3>
          <p className="mt-1 text-xs text-slate-500">
            Direct members round up to $0.0001 centicent; whole-cent shown here for conservative edge budgeting.
          </p>
          <div className="mt-4 space-y-2.5 font-mono text-xs tabular-nums">
            {[
              ['KXNBAGAME Taker (M=1)', leaderboard.fee_benchmarks_at_50c_100ct.kxnbagame_taker_usd, 'bg-rose-500'],
              ['KXMVE Combo Maker (M=2)', leaderboard.fee_benchmarks_at_50c_100ct.kxmve_combo_maker_m2_usd, 'bg-violet-500'],
              ['KXNBAGAME Maker (M=1)', leaderboard.fee_benchmarks_at_50c_100ct.kxnbagame_maker_m1_usd, 'bg-emerald-500'],
              ['KXBTCY (M=0, PDF ref)', leaderboard.fee_benchmarks_at_50c_100ct.kxbtcy_maker_taker_m0_usd, 'bg-slate-400'],
            ].map(([label, val, color]) => (
              <div key={String(label)}>
                <div className="mb-1 flex justify-between">
                  <span className="font-sans font-medium text-slate-700 dark:text-slate-300">{label}</span>
                  <span className="font-bold">${Number(val).toFixed(2)}</span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                  <div className={`h-full rounded-full ${color}`} style={{ width: `${(Number(val) / 2.0) * 100}%` }} />
                </div>
              </div>
            ))}
          </div>
          <div className="mt-4">
            <SourceLink url="https://kalshi.com/docs/kalshi-fee-schedule.pdf" label="Official Kalshi Fee Schedule PDF (July 7, 2026)" />
          </div>
        </div>
      </div>
    </div>
  );
}
