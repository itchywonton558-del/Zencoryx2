import type { OrderLevel } from '../types';
import { computeImpliedAsk } from '../utils/kalshiMath';

interface Props {
  yesBids: OrderLevel[];
  noBids: OrderLevel[];
  isSimulatedDepth: boolean;
  note: string;
  onSelectPrice: (side: 'YES' | 'NO', price: number) => void;
}

export function OrderBookPanel({ yesBids, noBids, isSimulatedDepth, note, onSelectPrice }: Props) {
  const bestYesBid = yesBids.length ? Math.max(...yesBids.map((x) => x.price)) : null;
  const impliedYesAsk = computeImpliedAsk(noBids);
  const spread = bestYesBid !== null && impliedYesAsk !== null ? impliedYesAsk - bestYesBid : null;

  const maxDepth = Math.max(
    1,
    ...yesBids.map((x) => x.contracts),
    ...noBids.map((x) => x.contracts),
  );

  // Convert NO bids to implied YES ask ladder (sorted high-to-low like a standard DOM)
  const askLadder = noBids
    .map((l) => ({ price: Number((1 - l.price).toFixed(2)), contracts: l.contracts }))
    .sort((a, b) => b.price - a.price);
  const bidLadder = [...yesBids].sort((a, b) => b.price - a.price);

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-950">
      <div className="mb-2 flex items-center justify-between">
        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-600 dark:text-slate-300">
            Order Book Depth (DOM Ladder)
          </h4>
          <p className="text-[11px] text-slate-500">
            {isSimulatedDepth ? 'Illustrative depth replay' : 'Closed / Snapshot'} &bull; YES Ask = 1 &minus; Best NO Bid
          </p>
        </div>
        {spread !== null && (
          <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold tabular-nums text-slate-700 dark:bg-slate-800 dark:text-slate-200">
            Spread ${spread.toFixed(2)}
          </span>
        )}
      </div>

      <div className="grid grid-cols-3 border-b border-slate-100 pb-1 text-[10px] font-semibold uppercase text-slate-400 dark:border-slate-800">
        <span>YES Price</span>
        <span className="text-right">Contracts</span>
        <span className="text-right">Side</span>
      </div>

      {askLadder.length === 0 && bidLadder.length === 0 ? (
        <p className="py-6 text-center text-xs text-slate-500">{note}</p>
      ) : (
        <div className="mt-1 space-y-0.5 font-mono text-xs tabular-nums">
          {askLadder.map((lvl) => (
            <button
              key={`ask-${lvl.price}`}
              onClick={() => onSelectPrice('YES', lvl.price)}
              className="relative grid w-full grid-cols-3 items-center rounded px-1.5 py-1 text-left transition hover:bg-rose-50 dark:hover:bg-rose-950/30"
            >
              <span
                className="pointer-events-none absolute inset-y-0 right-0 rounded bg-rose-500/10"
                style={{ width: `${(lvl.contracts / maxDepth) * 100}%` }}
              />
              <span className="relative font-semibold text-rose-700 dark:text-rose-400">${lvl.price.toFixed(2)}</span>
              <span className="relative text-right text-slate-700 dark:text-slate-200">{lvl.contracts.toLocaleString()}</span>
              <span className="relative text-right text-[10px] text-rose-600 dark:text-rose-400">ASK</span>
            </button>
          ))}

          <div className="my-1 flex items-center justify-between rounded bg-slate-100 px-2 py-1 text-[11px] font-semibold text-slate-700 dark:bg-slate-800/80 dark:text-slate-200">
            <span>Mid</span>
            <span>
              {bestYesBid !== null && impliedYesAsk !== null
                ? `$${((bestYesBid + impliedYesAsk) / 2).toFixed(2)}`
                : '—'}
            </span>
          </div>

          {bidLadder.map((lvl) => (
            <button
              key={`bid-${lvl.price}`}
              onClick={() => onSelectPrice('NO', Number((1 - lvl.price).toFixed(2)))}
              className="relative grid w-full grid-cols-3 items-center rounded px-1.5 py-1 text-left transition hover:bg-emerald-50 dark:hover:bg-emerald-950/30"
            >
              <span
                className="pointer-events-none absolute inset-y-0 right-0 rounded bg-emerald-500/10"
                style={{ width: `${(lvl.contracts / maxDepth) * 100}%` }}
              />
              <span className="relative font-semibold text-emerald-700 dark:text-emerald-400">${lvl.price.toFixed(2)}</span>
              <span className="relative text-right text-slate-700 dark:text-slate-200">{lvl.contracts.toLocaleString()}</span>
              <span className="relative text-right text-[10px] text-emerald-600 dark:text-emerald-400">BID</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
