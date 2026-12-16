import { openQuestions } from '../data';
import { GateBadge } from '../components/GateBadge';

export function QuestionsPage() {
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Open Questions ({openQuestions.questions.length})</h1>
        <p className="mt-1 text-xs text-slate-500">
          Decision-impacting unknowns separating the current seed snapshot from fully calibrated autonomous execution.
        </p>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        {openQuestions.questions.map((q) => (
          <div key={q.id} className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center justify-between">
              <span className="font-mono text-xs font-bold text-blue-600 dark:text-blue-400">{q.id}</span>
              <GateBadge tone="slate">{q.topic}</GateBadge>
            </div>
            <h2 className="mt-2 text-sm font-bold text-slate-900 dark:text-white">{q.question}</h2>
            <dl className="mt-3 space-y-2 text-xs">
              <div><dt className="font-semibold text-emerald-700 dark:text-emerald-400">What we know:</dt><dd className="text-slate-600 dark:text-slate-300">{q.what_we_know}</dd></div>
              <div><dt className="font-semibold text-amber-700 dark:text-amber-400">What we don&apos;t know:</dt><dd className="text-slate-600 dark:text-slate-300">{q.what_we_dont_know}</dd></div>
              <div><dt className="font-semibold text-rose-700 dark:text-rose-400">Decision impact:</dt><dd className="text-slate-600 dark:text-slate-300">{q.decision_impact}</dd></div>
              <div><dt className="font-semibold text-blue-700 dark:text-blue-400">How to discover:</dt><dd className="text-slate-600 dark:text-slate-300">{q.how_to_discover}</dd></div>
            </dl>
          </div>
        ))}
      </div>
    </div>
  );
}
