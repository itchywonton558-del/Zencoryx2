import { AlertOctagon } from 'lucide-react';
import { reviewItems } from '../data';
import { GateBadge } from '../components/GateBadge';
import { SourceLink } from '../components/SourceLink';

export function ReviewPage() {
  return (
    <div className="space-y-5">
      <div>
        <div className="flex items-center gap-2">
          <AlertOctagon className="h-6 w-6 text-rose-600" />
          <h1 className="text-2xl font-bold tracking-tight">Flagged for Review ({reviewItems.items.length})</h1>
        </div>
        <p className="mt-1 text-xs text-slate-500">
          Every anomaly, credential exposure notice, source conflict, data lag, and policy variance logged transparently.
        </p>
      </div>
      <div className="space-y-3">
        {reviewItems.items.map((item) => (
          <div key={item.id} className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-xs font-bold text-slate-500">{item.id}</span>
                <h2 className="text-sm font-bold text-slate-900 dark:text-white">{item.title}</h2>
              </div>
              <div className="flex items-center gap-1.5">
                <GateBadge tone={item.severity === 'CRITICAL' || item.severity === 'HIGH' ? 'red' : item.severity === 'MEDIUM' ? 'amber' : 'slate'}>
                  {item.severity}
                </GateBadge>
                <GateBadge tone="blue">{item.category}</GateBadge>
                <GateBadge tone="slate">{item.status}</GateBadge>
              </div>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-600 dark:text-slate-300">{item.detail}</p>
            <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2 text-[11px] dark:border-slate-800">
              <span className="text-slate-600 dark:text-slate-400">
                <strong>Resolution Action:</strong> {item.resolution_action}
              </span>
              <SourceLink url={item.source_url} label="Evidence" />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
