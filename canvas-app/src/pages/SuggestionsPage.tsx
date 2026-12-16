import { suggestionsDataDoc } from '../data';
import { GateBadge } from '../components/GateBadge';

export function SuggestionsPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Suggestions &amp; Roadmap</h1>
        <p className="mt-1 text-xs text-slate-500">
          Prioritized improvements ranked by expected decision impact and calibration safety.
        </p>
      </div>
      <div className="space-y-3">
        {suggestionsDataDoc.suggestions.map((s) => (
          <div key={s.id} className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs font-bold text-slate-500">{s.id}</span>
                <h2 className="text-sm font-bold">{s.title}</h2>
              </div>
              <div className="flex gap-1.5">
                <GateBadge tone={s.priority === 'HIGH' ? 'red' : s.priority === 'MEDIUM' ? 'amber' : 'slate'}>{s.priority}</GateBadge>
                <GateBadge tone="blue">{s.area}</GateBadge>
                <GateBadge tone="slate">{s.status}</GateBadge>
              </div>
            </div>
            <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">{s.detail}</p>
            <p className="mt-1 text-[11px] font-medium text-emerald-700 dark:text-emerald-400">Benefit: {s.decision_benefit}</p>
          </div>
        ))}
      </div>
      <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <h3 className="mb-3 text-sm font-bold">Release Changelog</h3>
        <div className="space-y-2 text-xs">
          {suggestionsDataDoc.changelog.map((c) => (
            <div key={c.version} className="flex flex-wrap gap-3">
              <span className="font-mono font-bold text-blue-600">v{c.version}</span>
              <span className="font-mono text-slate-500">{c.date}</span>
              <span className="text-slate-700 dark:text-slate-300">{c.note}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
