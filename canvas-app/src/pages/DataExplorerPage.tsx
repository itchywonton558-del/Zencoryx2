import { useState } from 'react';
import { Calculator, Download } from 'lucide-react';
import { arenas, luckTable, teams } from '../data';
import { calculateKalshiFee, exportCsv } from '../utils/kalshiMath';
import { GateBadge } from '../components/GateBadge';
import { SourceLink } from '../components/SourceLink';

export function DataExplorerPage() {
  const [tab, setTab] = useState<'teams' | 'arenas' | 'fees'>('teams');
  const [feePrice, setFeePrice] = useState(0.50);
  const [feeQty, setFeeQty] = useState(100);
  const [feeSeries, setFeeSeries] = useState('KXNBAGAME');
  const [centicent, setCenticent] = useState(false);

  const luckMap = Object.fromEntries(luckTable.map((l) => [l.abbr, l]));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Teams, Arenas &amp; Fee Calculator</h1>
          <p className="mt-1 text-xs text-slate-500">
            All 30 verified 2026&ndash;27 NBA teams, Four Factors, Pythagorean luck z-scores, 30 verified arena coordinates, and July 7, 2026 Kalshi fee math.
          </p>
        </div>
        {tab === 'teams' && (
          <button
            onClick={() =>
              exportCsv(
                'zencoryx2_teams_2026-27.csv',
                ['abbr', 'name', 'w', 'l', 'home', 'road', 'ortg', 'drtg', 'nrtg', 'pace', 'srs', 'luck_z', 'standings_url'],
                teams.map((t) => [t.abbr, t.name, t.w, t.l, `${t.home_w}-${t.home_l}`, `${t.road_w}-${t.road_l}`, t.ortg, t.drtg, t.nrtg, t.pace, t.srs, luckMap[t.abbr]?.luck_z ?? '', t.standings_url]),
              )
            }
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900"
          >
            <Download className="h-3.5 w-3.5" /> Export Teams CSV
          </button>
        )}
      </div>

      {/* Tabs */}
      <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 text-xs font-semibold dark:border-slate-800 dark:bg-slate-900">
        {([
          ['teams', 'All 30 Teams + Four Factors'],
          ['arenas', '30 Arenas (Travel Haversine)'],
          ['fees', 'Kalshi Fee Calculator'],
        ] as ['teams' | 'arenas' | 'fees', string][]).map(([k, lbl]) => (
          <button
            key={k}
            onClick={() => setTab(k)}
            className={`rounded-lg px-3.5 py-1.5 transition ${tab === k ? 'bg-blue-600 text-white shadow-sm' : 'text-slate-600 dark:text-slate-300'}`}
          >
            {lbl}
          </button>
        ))}
      </div>

      {tab === 'teams' && (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 text-[10px] uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
                <tr>
                  <th className="px-3 py-2">Team</th>
                  <th className="px-3 py-2 text-right">W&ndash;L (H / R)</th>
                  <th className="px-3 py-2 text-right">ORtg / DRtg / NRtg</th>
                  <th className="px-3 py-2 text-right">Pace</th>
                  <th className="px-3 py-2 text-right">SRS (SOS)</th>
                  <th className="px-3 py-2 text-right">Off eFG / TOV / ORB</th>
                  <th className="px-3 py-2 text-right">Luck z</th>
                  <th className="px-3 py-2">Flag</th>
                  <th className="px-3 py-2">Sources</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-mono tabular-nums dark:divide-slate-800">
                {teams.map((t) => {
                  const lk = luckMap[t.abbr];
                  return (
                    <tr key={t.abbr} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40">
                      <td className="px-3 py-2 font-sans">
                        <span className="font-mono font-bold">{t.abbr}</span>{' '}
                        <span className="text-slate-600 dark:text-slate-400">{t.name}</span>
                      </td>
                      <td className="px-3 py-2 text-right">
                        <span className="font-bold">{t.w}&ndash;{t.l}</span>{' '}
                        <span className="text-[10px] text-slate-500">({t.home_w}-{t.home_l} / {t.road_w}-{t.road_l})</span>
                      </td>
                      <td className="px-3 py-2 text-right">
                        {t.ortg.toFixed(1)} / {t.drtg.toFixed(1)} /{' '}
                        <span className={t.nrtg >= 0 ? 'font-bold text-emerald-700 dark:text-emerald-400' : 'font-bold text-rose-700 dark:text-rose-400'}>
                          {t.nrtg >= 0 ? `+${t.nrtg.toFixed(1)}` : t.nrtg.toFixed(1)}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right">{t.pace.toFixed(1)}</td>
                      <td className="px-3 py-2 text-right">{t.srs >= 0 ? `+${t.srs.toFixed(2)}` : t.srs.toFixed(2)} <span className="text-[10px] text-slate-400">({t.sos.toFixed(2)})</span></td>
                      <td className="px-3 py-2 text-right text-[11px]">{(t.off_efg * 100).toFixed(1)} / {t.off_tov.toFixed(1)} / {t.off_orb.toFixed(1)}</td>
                      <td className={`px-3 py-2 text-right font-bold ${lk && Math.abs(lk.luck_z) > 1.5 ? 'text-rose-700 dark:text-rose-400' : ''}`}>
                        {lk ? `${lk.luck_z >= 0 ? '+' : ''}${lk.luck_z.toFixed(2)}` : '—'}
                      </td>
                      <td className="px-3 py-2 font-sans">
                        {t.freshness_flag ? <GateBadge tone="amber">{t.freshness_flag}</GateBadge> : <span className="text-[10px] text-emerald-600">Synced</span>}
                      </td>
                      <td className="px-3 py-2 font-sans">
                        <div className="flex gap-2">
                          <SourceLink url={t.standings_url} label="NBA" />
                          <SourceLink url={t.efficiency_url} label="BRef" />
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'arenas' && (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 text-[10px] uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
                <tr>
                  <th className="px-3 py-2">Team</th>
                  <th className="px-3 py-2">Arena (2026&ndash;27 Verified Name)</th>
                  <th className="px-3 py-2">City</th>
                  <th className="px-3 py-2 text-right">Lat / Lon</th>
                  <th className="px-3 py-2">IANA Timezone</th>
                  <th className="px-3 py-2">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {arenas.map((a) => (
                  <tr key={a.abbr}>
                    <td className="px-3 py-2 font-mono font-bold">{a.abbr}</td>
                    <td className="px-3 py-2 font-semibold">{a.arena}</td>
                    <td className="px-3 py-2 text-slate-600 dark:text-slate-400">{a.city}</td>
                    <td className="px-3 py-2 text-right font-mono tabular-nums text-[11px]">{a.lat.toFixed(4)}, {a.lon.toFixed(4)}</td>
                    <td className="px-3 py-2 font-mono text-[11px] text-slate-500">{a.tz}</td>
                    <td className="px-3 py-2"><SourceLink url={a.source_url} label="Ref" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'fees' && (
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <div className="mb-3 flex items-center gap-2">
              <Calculator className="h-4 w-4 text-blue-600" />
              <h3 className="text-sm font-bold">Official July 7, 2026 Kalshi Fee Calculator</h3>
            </div>
            <div className="space-y-3 text-xs">
              <div>
                <label className="mb-1 block font-medium">Series Prefix</label>
                <select
                  value={feeSeries}
                  onChange={(e) => setFeeSeries(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-mono dark:border-slate-700 dark:bg-slate-950"
                >
                  <option value="KXNBAGAME">KXNBAGAME (M=1 Maker, T=1 Taker)</option>
                  <option value="KXNBATOTAL">KXNBATOTAL (M=1 Maker, T=1 Taker)</option>
                  <option value="KXNBASPREAD">KXNBASPREAD (M=1 Maker, T=1 Taker)</option>
                  <option value="KXMVE">KXMVE Combos (M=2 Maker, T=1 Taker)</option>
                  <option value="KXBTCY">KXBTCY Crypto (M=0, T=0 — verify PDF p.2)</option>
                  <option value="KXFEDDECISION">KXFEDDECISION (M=1, T=1 — verify PDF p.2)</option>
                </select>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block font-medium">Contract Price ($)</label>
                  <input type="number" min="0.01" max="0.99" step="0.01" value={feePrice} onChange={(e) => setFeePrice(Math.max(0.01, Math.min(0.99, Number(e.target.value) || 0.01)))} className="w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-mono font-bold dark:border-slate-700 dark:bg-slate-950" />
                </div>
                <div>
                  <label className="mb-1 block font-medium">Contracts (C)</label>
                  <input type="number" min="1" max="10000" value={feeQty} onChange={(e) => setFeeQty(Math.max(1, Number(e.target.value) || 1))} className="w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-mono font-bold dark:border-slate-700 dark:bg-slate-950" />
                </div>
              </div>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={centicent} onChange={(e) => setCenticent(e.target.checked)} />
                Direct member centicent rounding ($0.0001) instead of whole-cent ($0.01)
              </label>
            </div>
            <div className="mt-4 grid grid-cols-2 gap-3 font-mono tabular-nums">
              <div className="rounded-lg bg-emerald-50 p-3 dark:bg-emerald-950/30">
                <div className="font-sans text-[11px] font-semibold text-emerald-800 dark:text-emerald-300">Maker Fee</div>
                <div className="mt-1 text-2xl font-bold text-emerald-700 dark:text-emerald-400">
                  ${calculateKalshiFee(feePrice, feeQty, 'maker', feeSeries, centicent).toFixed(centicent ? 4 : 2)}
                </div>
              </div>
              <div className="rounded-lg bg-rose-50 p-3 dark:bg-rose-950/30">
                <div className="font-sans text-[11px] font-semibold text-rose-800 dark:text-rose-300">Taker Fee</div>
                <div className="mt-1 text-2xl font-bold text-rose-700 dark:text-rose-400">
                  ${calculateKalshiFee(feePrice, feeQty, 'taker', feeSeries, centicent).toFixed(centicent ? 4 : 2)}
                </div>
              </div>
            </div>
            <div className="mt-3">
              <SourceLink url="https://kalshi.com/docs/kalshi-fee-schedule.pdf" label="Official Fee Schedule PDF" />
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 text-xs dark:border-slate-800 dark:bg-slate-900">
            <h3 className="mb-2 text-sm font-bold">Formulas (Effective July 7, 2026)</h3>
            <div className="space-y-2 rounded-lg bg-slate-50 p-3 font-mono text-[11px] dark:bg-slate-950">
              <div>Taker = round_up(M &times; 0.07 &times; C &times; P &times; (1 &minus; P))</div>
              <div>Maker = round_up(M &times; 0.0175 &times; C &times; P &times; (1 &minus; P))</div>
            </div>
            <ul className="mt-3 list-inside list-disc space-y-1 text-slate-600 dark:text-slate-400">
              <li>Settlement fee: <strong>$0.00</strong></li>
              <li>Membership fee: <strong>$0.00</strong></li>
              <li>ACH deposit / withdrawal fee: <strong>$0.00</strong></li>
              <li>Note: Series multipliers for <code className="font-mono">KXBTCY/KXETHY</code> &amp; <code className="font-mono">KXFEDDECISION</code> are flagged to double-check against page 2 of the PDF.</li>
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}
