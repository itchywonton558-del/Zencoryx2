import { useMemo, useState } from 'react';
import { ExternalLink, AlertTriangle } from 'lucide-react';
import type { MarketHistoryPoint } from '../types';
import { detectPriceJumps } from '../utils/kalshiMath';

type RangeKey = 'S' | 'M' | 'H' | 'ALL';

interface Props {
  points: MarketHistoryPoint[];
  isSimulated: boolean;
  note: string;
  ticker: string;
}

export function PriceCanvasChart({ points, isSimulated, note, ticker }: Props) {
  const [range, setRange] = useState<RangeKey>('ALL');
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  const filtered = useMemo(() => {
    if (!points.length || range === 'ALL') return points;
    const windowSec = range === 'S' ? 1800 : range === 'M' ? 7200 : 21600;
    const maxT = Math.max(...points.map((p) => p.t_sec));
    const sub = points.filter((p) => maxT - p.t_sec <= windowSec);
    return sub.length >= 2 ? sub : points;
  }, [points, range]);

  const jumps = useMemo(() => detectPriceJumps(filtered, 0.10), [filtered]);

  if (!points.length) {
    return (
      <div className="flex h-56 flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-slate-50 p-6 text-center dark:border-slate-700 dark:bg-slate-900/50">
        <p className="text-sm font-medium text-slate-600 dark:text-slate-300">No verified price ticks archived for {ticker}</p>
        <p className="mt-1 text-xs text-slate-500">{note}</p>
      </div>
    );
  }

  const width = 680;
  const height = 240;
  const padL = 44;
  const padR = 16;
  const padT = 18;
  const padB = 30;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const xPos = (i: number) =>
    filtered.length === 1 ? padL + plotW / 2 : padL + (i / (filtered.length - 1)) * plotW;
  const yPos = (p: number) => padT + (1 - Math.max(0, Math.min(1, p))) * plotH;

  const linePath = filtered
    .map((pt, i) => `${i === 0 ? 'M' : 'L'} ${xPos(i).toFixed(1)} ${yPos(pt.price).toFixed(1)}`)
    .join(' ');
  const areaPath = `${linePath} L ${xPos(filtered.length - 1).toFixed(1)} ${(padT + plotH).toFixed(1)} L ${xPos(0).toFixed(1)} ${(padT + plotH).toFixed(1)} Z`;

  const active = hoverIdx !== null && filtered[hoverIdx] ? filtered[hoverIdx] : filtered[filtered.length - 1];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="font-mono text-2xl font-bold tabular-nums text-slate-900 dark:text-white">
            ${active.price.toFixed(2)}
          </span>
          <span className="text-xs font-medium text-slate-500">{active.label}</span>
          {isSimulated && (
            <span className="inline-flex items-center gap-1 rounded bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800 ring-1 ring-amber-200 dark:bg-amber-950/60 dark:text-amber-300 dark:ring-amber-800">
              <AlertTriangle className="h-3 w-3" /> OFFLINE REPLAY
            </span>
          )}
        </div>
        <div className="inline-flex rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-xs dark:border-slate-700 dark:bg-slate-800">
          {([
            ['S', 'Sec / 30m'],
            ['M', 'Min / 2h'],
            ['H', 'Hr / 6h'],
            ['ALL', 'All'],
          ] as [RangeKey, string][]).map(([k, lbl]) => (
            <button
              key={k}
              onClick={() => setRange(k)}
              className={`rounded-md px-2.5 py-1 font-medium transition ${
                range === k
                  ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-950 dark:text-white'
                  : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white'
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white p-2 dark:border-slate-800 dark:bg-slate-950">
        <svg viewBox={`0 0 ${width} ${height}`} className="h-56 w-full select-none" onMouseLeave={() => setHoverIdx(null)}>
          <defs>
            <linearGradient id="priceFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#1d6feb" stopOpacity="0.20" />
              <stop offset="100%" stopColor="#1d6feb" stopOpacity="0.01" />
            </linearGradient>
          </defs>
          {[0, 0.25, 0.5, 0.75, 1].map((g) => (
            <g key={g}>
              <line x1={padL} x2={width - padR} y1={yPos(g)} y2={yPos(g)} stroke="#e2e8f0" strokeDasharray={g === 0.5 ? '4 4' : undefined} className="dark:stroke-slate-800" />
              <text x={padL - 8} y={yPos(g) + 4} textAnchor="end" className="fill-slate-400 text-[10px] font-mono">
                ${g.toFixed(2)}
              </text>
            </g>
          ))}

          {filtered.length > 1 && <path d={areaPath} fill="url(#priceFill)" />}
          {filtered.length > 1 && <path d={linePath} fill="none" stroke="#1d6feb" strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />}

          {filtered.map((pt, i) => {
            const isJump = jumps.some((j) => j.index === i);
            const jumpObj = jumps.find((j) => j.index === i);
            const cx = xPos(i);
            const cy = yPos(pt.price);
            return (
              <g key={`${pt.label}-${i}`} className="cursor-pointer" onMouseEnter={() => setHoverIdx(i)}>
                <rect x={cx - 24} y={padT} width={48} height={plotH} fill="transparent" />
                {hoverIdx === i && (
                  <line x1={cx} x2={cx} y1={padT} y2={padT + plotH} stroke="#94a3b8" strokeDasharray="3 3" />
                )}
                <circle
                  cx={cx}
                  cy={cy}
                  r={isJump ? 6 : hoverIdx === i ? 5 : 3.5}
                  fill={isJump ? (jumpObj && jumpObj.delta >= 0 ? '#059669' : '#dc2626') : '#1d6feb'}
                  stroke="#fff"
                  strokeWidth="2"
                />
                {isJump && jumpObj && (
                  <text
                    x={cx}
                    y={cy < padT + 26 ? cy + 18 : cy - 12}
                    textAnchor="middle"
                    className={`text-[10px] font-mono font-bold ${jumpObj.delta >= 0 ? 'fill-emerald-700 dark:fill-emerald-400' : 'fill-rose-700 dark:fill-rose-400'}`}
                  >
                    {jumpObj.delta >= 0 ? '+' : ''}${jumpObj.delta.toFixed(2)}
                  </text>
                )}
                <text x={cx} y={height - 10} textAnchor="middle" className="fill-slate-500 text-[10px]">
                  {pt.label}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      <p className="text-[11px] text-slate-500 dark:text-slate-400">{note}</p>

      {jumps.length > 0 && (
        <div className="space-y-1.5 rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-900/60">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Detected Moves &ge; $0.10 ({jumps.length})
          </p>
          {jumps.map((j, idx) => (
            <div key={idx} className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2">
                <span className={`font-mono font-bold tabular-nums ${j.delta >= 0 ? 'text-emerald-700 dark:text-emerald-400' : 'text-rose-700 dark:text-rose-400'}`}>
                  {j.delta >= 0 ? '+' : ''}${j.delta.toFixed(2)}
                </span>
                <span className="text-slate-700 dark:text-slate-200">
                  {j.point.label}: ${j.prevPrice.toFixed(2)} &rarr; ${j.point.price.toFixed(2)}
                  {j.point.event ? ` — ${j.point.event}` : ''}
                </span>
              </div>
              {j.point.event_url && (
                <a href={j.point.event_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-blue-600 hover:underline dark:text-blue-400">
                  Event link <ExternalLink className="h-3 w-3" />
                </a>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
