import { toolsStatus } from '../data';
import { GateBadge } from '../components/GateBadge';
import { SourceLink } from '../components/SourceLink';

export function ToolsPage() {
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Tools, Connectors &amp; Egress Limits</h1>
        <p className="mt-1 text-xs text-slate-500">
          Audited UTC: {toolsStatus.audited_at_utc}. Sandbox egress limits outbound direct HTTP/WS to GitHub, npm, and PyPI; live NBA/Kalshi polling runs in GitHub Actions.
        </p>
      </div>
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-200 bg-slate-50 text-[10px] uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
            <tr>
              <th className="px-4 py-2.5">Integration / Tool</th>
              <th className="px-4 py-2.5">Status</th>
              <th className="px-4 py-2.5">Scope</th>
              <th className="px-4 py-2.5">Limitations</th>
              <th className="px-4 py-2.5">Ref</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {toolsStatus.tools.map((t) => (
              <tr key={t.name}>
                <td className="px-4 py-3 font-bold">{t.name}</td>
                <td className="px-4 py-3">
                  <GateBadge tone={t.status === 'ENABLED' || t.status === 'ACTIVE' ? 'emerald' : t.status === 'DISCONNECTED' ? 'slate' : 'amber'}>
                    {t.status}
                  </GateBadge>
                </td>
                <td className="px-4 py-3 text-slate-600 dark:text-slate-300">{t.scope}</td>
                <td className="px-4 py-3 text-slate-500">{t.limitations}</td>
                <td className="px-4 py-3"><SourceLink url={t.source_url} label="Docs" /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
