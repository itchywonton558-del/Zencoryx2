import {
  Activity,
  AlertOctagon,
  BarChart3,
  CandlestickChart,
  Database,
  HelpCircle,
  LayoutDashboard,
  Lightbulb,
  Lock,
  Menu,
  Moon,
  ShieldCheck,
  Sun,
  Wrench,
  X,
} from 'lucide-react';
import { useState } from 'react';
import { reviewItems, runtimeStatus } from '../data';

export type PageId =
  | 'overview'
  | 'canvas'
  | 'projections'
  | 'bets'
  | 'injuries'
  | 'strategies'
  | 'ledger'
  | 'data'
  | 'questions'
  | 'suggestions'
  | 'tools'
  | 'review';

interface NavGroup {
  label: string;
  items: { id: PageId; label: string; icon: React.ComponentType<{ className?: string }>; badge?: string }[];
}

const NAV_GROUPS: NavGroup[] = [
  {
    label: 'Workspace',
    items: [
      { id: 'overview', label: 'Executive Summary', icon: LayoutDashboard },
      { id: 'canvas', label: 'Kalshi Canvas', icon: CandlestickChart, badge: 'REPLAY' },
    ],
  },
  {
    label: 'Surfaces (Split)',
    items: [
      { id: 'projections', label: 'Projections (Safe)', icon: BarChart3 },
      { id: 'bets', label: 'Bets (Gated)', icon: Lock, badge: '0' },
    ],
  },
  {
    label: 'Research & Audit',
    items: [
      { id: 'injuries', label: 'Injuries & Flow', icon: Activity },
      { id: 'strategies', label: 'Strategies & Lab', icon: ShieldCheck },
      { id: 'ledger', label: 'Ledger & Finals', icon: ShieldCheck },
      { id: 'data', label: 'Teams, Arenas & Fees', icon: Database },
    ],
  },
  {
    label: 'Governance',
    items: [
      { id: 'questions', label: 'Open Questions', icon: HelpCircle },
      { id: 'suggestions', label: 'Suggestions', icon: Lightbulb },
      { id: 'tools', label: 'Tools & Limits', icon: Wrench },
      { id: 'review', label: 'Flagged for Review', icon: AlertOctagon, badge: String(reviewItems.items.length) },
    ],
  },
];

interface Props {
  active: PageId;
  onSelect: (p: PageId) => void;
  dark: boolean;
  onToggleDark: () => void;
  children: React.ReactNode;
}

export function Layout({ active, onSelect, dark, onToggleDark, children }: Props) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const sidebar = (
    <div className="flex h-full flex-col justify-between p-3">
      <div className="space-y-5">
        <div className="flex items-center justify-between px-2 pt-1">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600 font-mono text-sm font-bold text-white shadow-sm">
              Z2
            </div>
            <div>
              <div className="text-sm font-bold leading-none tracking-tight text-slate-900 dark:text-white">Zencoryx2</div>
              <div className="mt-0.5 text-[10px] font-medium uppercase tracking-wider text-slate-500">
                NBA &bull; Kalshi Demo
              </div>
            </div>
          </div>
          <button
            className="rounded p-1 text-slate-500 hover:bg-slate-100 lg:hidden dark:hover:bg-slate-800"
            onClick={() => setMobileOpen(false)}
            aria-label="Close menu"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="space-y-4">
          {NAV_GROUPS.map((grp) => (
            <div key={grp.label}>
              <div className="mb-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                {grp.label}
              </div>
              <div className="space-y-0.5">
                {grp.items.map((item) => {
                  const Icon = item.icon;
                  const isActive = active === item.id;
                  return (
                    <button
                      key={item.id}
                      onClick={() => {
                        onSelect(item.id);
                        setMobileOpen(false);
                      }}
                      className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-[13px] font-medium transition ${
                        isActive
                          ? 'bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300'
                          : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/70 dark:hover:text-white'
                      }`}
                    >
                      <span className="flex items-center gap-2.5">
                        <Icon className="h-4 w-4 shrink-0" />
                        {item.label}
                      </span>
                      {item.badge && (
                        <span
                          className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                            item.id === 'review'
                              ? 'bg-rose-100 text-rose-700 dark:bg-rose-950 dark:text-rose-300'
                              : item.id === 'bets'
                              ? 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300'
                              : 'bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300'
                          }`}
                        >
                          {item.badge}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>
      </div>

      <div className="space-y-2 border-t border-slate-200 pt-3 dark:border-slate-800">
        <div className="rounded-lg bg-slate-100 p-2.5 text-[11px] dark:bg-slate-900">
          <div className="font-semibold text-slate-700 dark:text-slate-200">Paper / Offline Mode</div>
          <div className="mt-0.5 text-slate-500">Ledger Valid &bull; {runtimeStatus.ledger_entries} entries</div>
          <div className="mt-0.5 text-slate-500">Injury Rev: {runtimeStatus.injury_report_revision_et}</div>
        </div>
        <button
          onClick={onToggleDark}
          className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-200 py-1.5 text-xs font-medium text-slate-600 transition hover:bg-slate-100 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
        >
          {dark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
          {dark ? 'Light Terminal' : 'Dark Terminal'}
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 transition-colors dark:bg-slate-950 dark:text-slate-100">
      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="fixed inset-0 bg-slate-950/50" onClick={() => setMobileOpen(false)} />
          <aside className="fixed inset-y-0 left-0 w-64 border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-950">
            {sidebar}
          </aside>
        </div>
      )}

      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 hidden w-64 border-r border-slate-200 bg-white lg:block dark:border-slate-800 dark:bg-slate-950">
        {sidebar}
      </aside>

      <div className="lg:pl-64">
        {/* Top bar */}
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200 bg-white/90 px-4 py-2.5 backdrop-blur dark:border-slate-800 dark:bg-slate-950/90">
          <div className="flex items-center gap-3">
            <button
              className="rounded-md border border-slate-200 p-1.5 text-slate-600 lg:hidden dark:border-slate-700 dark:text-slate-300"
              onClick={() => setMobileOpen(true)}
              aria-label="Open menu"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-0.5 font-semibold text-amber-800 ring-1 ring-amber-200 dark:bg-amber-950/60 dark:text-amber-300 dark:ring-amber-800">
                <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
                OFFLINE VERIFIED SNAPSHOT (Dec 16, 2026)
              </span>
              <span className="hidden text-slate-500 sm:inline">
                Projection Surface Safe &bull; Bet Surface Gated (0 unlocked)
              </span>
            </div>
          </div>
          <div className="flex items-center gap-3 text-xs">
            <a
              href="/Zencoryx2/"
              className="font-medium text-slate-600 hover:text-slate-900 hover:underline dark:text-slate-400 dark:hover:text-white"
            >
              &larr; Main Lab
            </a>
            <a
              href="https://github.com/itchywonton558-del/Zencoryx2"
              target="_blank"
              rel="noreferrer"
              className="font-medium text-blue-600 hover:underline dark:text-blue-400"
            >
              GitHub Repo &rarr;
            </a>
          </div>
        </header>

        <main className="mx-auto max-w-[1440px] p-4 sm:p-6">{children}</main>
      </div>
    </div>
  );
}
