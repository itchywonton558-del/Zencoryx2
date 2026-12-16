import { useEffect, useMemo, useState } from 'react';
import { AlertCircle, CheckCircle2, Search, Trash2 } from 'lucide-react';
import { kalshiMeta, kalshiTopics } from '../data';
import type { KalshiMarket, PaperTrade } from '../types';
import { calculateKalshiFee, computeImpliedAsk } from '../utils/kalshiMath';
import { PriceCanvasChart } from '../components/PriceCanvasChart';
import { OrderBookPanel } from '../components/OrderBookPanel';
import { GateBadge } from '../components/GateBadge';
import { SourceLink } from '../components/SourceLink';

const STORAGE_KEY = 'zencoryx2_paper_blotter_v1';

export function CanvasPage() {
  const [topicId, setTopicId] = useState<string>(kalshiTopics[0]?.topic_id ?? 'nba_games');
  const [search, setSearch] = useState('');
  const [selectedTicker, setSelectedTicker] = useState<string>(kalshiTopics[0]?.markets[0]?.ticker ?? '');
  const [side, setSide] = useState<'YES' | 'NO'>('YES');
  const [role, setRole] = useState<'taker' | 'maker'>('maker');
  const [price, setPrice] = useState<number>(0.52);
  const [contracts, setContracts] = useState<number>(25);
  const [blotter, setBlotter] = useState<PaperTrade[]>(() => {
    try {
      return JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]') as PaperTrade[];
    } catch {
      return [];
    }
  });
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(blotter));
  }, [blotter]);

  const activeTopic = useMemo(
    () => kalshiTopics.find((t) => t.topic_id === topicId) ?? kalshiTopics[0],
    [topicId],
  );

  const filteredMarkets = useMemo(() => {
    const q = search.trim().toLowerCase();
    return activeTopic.markets.filter(
      (m) =>
        !q ||
        m.ticker.toLowerCase().includes(q) ||
        m.title.toLowerCase().includes(q) ||
        m.subtitle.toLowerCase().includes(q),
    );
  }, [activeTopic, search]);

  const activeMarket: KalshiMarket = useMemo(() => {
    return (
      activeTopic.markets.find((m) => m.ticker === selectedTicker) ??
      activeTopic.markets[0]
    );
  }, [activeTopic, selectedTicker]);

  const handleSelectTopic = (id: string) => {
    setTopicId(id);
    const nextTopic = kalshiTopics.find((t) => t.topic_id === id);
    if (nextTopic?.markets[0]) {
      setSelectedTicker(nextTopic.markets[0].ticker);
      if (nextTopic.markets[0].yes_price !== null) setPrice(nextTopic.markets[0].yes_price);
    }
  };

  const handleSelectMarket = (m: KalshiMarket) => {
    setSelectedTicker(m.ticker);
    if (m.yes_price !== null) setPrice(m.yes_price);
    else if (m.pregame_yes_price !== undefined) setPrice(m.pregame_yes_price);
  };

  const feeUsd = calculateKalshiFee(price, contracts, role, activeMarket.ticker, false);
  const notionalUsd = Number((price * contracts).toFixed(2));
  const totalCostUsd = Number((notionalUsd + feeUsd).toFixed(2));
  const maxPayoutUsd = contracts;

  const impliedAsk = computeImpliedAsk(activeMarket.orderbook_replay.no_bids);

  const submitPaperTrade = () => {
    if (price <= 0 || price >= 1 || contracts <= 0) return;
    const trade: PaperTrade = {
      id: `PT-${Date.now().toString(36).toUpperCase()}`,
      createdAt: new Date().toISOString().slice(11, 19) + 'Z',
      ticker: activeMarket.ticker,
      title: activeMarket.title,
      side,
      role,
      price,
      contracts,
      feeUsd,
      totalCostUsd,
      category: activeTopic.label,
    };
    setBlotter((prev) => [trade, ...prev]);
    setToast(`Simulated ${side} ${contracts}x ${activeMarket.ticker} @ $${price.toFixed(2)} (fee $${feeUsd.toFixed(2)})`);
    setTimeout(() => setToast(null), 3200);
  };

  return (
    <div className="space-y-5">
      {/* Header + Offline Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            Kalshi Canvas Workspace
          </h1>
          <p className="text-xs text-slate-500">
            Inspired by <code className="rounded bg-slate-200 px-1 dark:bg-slate-800">pro.kalshi.com/canvas</code> &bull; Topics strictly separated &bull; Demo API host: <code className="text-[11px]">{kalshiMeta.environments.demo_rest_primary}</code>
          </p>
        </div>
        <GateBadge tone="amber">
          <AlertCircle className="mr-1 h-3.5 w-3.5" /> PAPER REPLAY &bull; DEMO RELAY OFFLINE
        </GateBadge>
      </div>

      {/* Topic Switcher (Strictly Separated) */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-2 dark:border-slate-800 dark:bg-slate-900">
        <div className="flex flex-wrap gap-1.5">
          {kalshiTopics.map((t) => (
            <button
              key={t.topic_id}
              onClick={() => handleSelectTopic(t.topic_id)}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                topicId === t.topic_id
                  ? 'bg-blue-600 text-white shadow-sm'
                  : 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800'
              }`}
            >
              {t.label} <span className="ml-1 opacity-75">({t.markets.length})</span>
            </button>
          ))}
        </div>
        <div className="relative w-full sm:w-64">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter ticker or team..."
            className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs outline-none focus:border-blue-500 dark:border-slate-700 dark:bg-slate-950"
          />
        </div>
      </div>

      {toast && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300">
          <CheckCircle2 className="h-4 w-4" /> {toast}
        </div>
      )}

      {/* 3-Column Trading Canvas */}
      <div className="grid gap-4 xl:grid-cols-12">
        {/* Left: Market Watchlist */}
        <div className="xl:col-span-3 space-y-2 rounded-xl border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center justify-between px-1 pb-1">
            <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              {activeTopic.label}
            </span>
            <span className="font-mono text-[10px] text-slate-400">
              {activeTopic.series_tickers.slice(0, 2).join(', ')}
            </span>
          </div>
          <div className="max-h-[540px] space-y-1.5 overflow-y-auto pr-1">
            {filteredMarkets.map((m) => {
              const selected = m.ticker === activeMarket.ticker;
              return (
                <button
                  key={m.ticker}
                  onClick={() => handleSelectMarket(m)}
                  className={`w-full rounded-lg border p-2.5 text-left transition ${
                    selected
                      ? 'border-blue-500 bg-blue-50/70 dark:border-blue-500 dark:bg-blue-950/40'
                      : 'border-slate-100 bg-slate-50/60 hover:border-slate-300 dark:border-slate-800 dark:bg-slate-950/50'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="text-xs font-bold leading-snug text-slate-900 dark:text-white">
                      {m.title}
                    </div>
                    <span className="shrink-0 font-mono text-xs font-bold tabular-nums text-blue-700 dark:text-blue-400">
                      {m.yes_price !== null
                        ? `$${m.yes_price.toFixed(2)}`
                        : m.pregame_yes_price !== undefined
                        ? `$${m.pregame_yes_price.toFixed(2)}`
                        : '—'}
                    </span>
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[10px] text-slate-500">
                    <span className="font-mono">{m.ticker.split('-').slice(-1)[0]}</span>
                    <span>{m.volume_usd ? `$${m.volume_usd.toLocaleString()} vol` : m.status}</span>
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        {/* Center: Price Canvas Chart + Contract Info + DOM Ladder */}
        <div className="xl:col-span-6 space-y-4">
          <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <div className="mb-3 flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3 dark:border-slate-800">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-base font-bold text-slate-900 dark:text-white">{activeMarket.title}</h2>
                  <GateBadge tone={activeMarket.status === 'VERIFIED_CLOSED' ? 'slate' : activeMarket.status === 'PREGAME_VERIFIED' ? 'emerald' : 'amber'}>
                    {activeMarket.status}
                  </GateBadge>
                </div>
                <p className="mt-0.5 text-xs text-slate-500">{activeMarket.subtitle}</p>
                <p className="mt-1 font-mono text-[10px] text-slate-400">
                  {activeMarket.ticker} &bull; Quote TS: {activeMarket.quote_timestamp_et}
                </p>
              </div>
              <SourceLink url={activeMarket.source_url} label="Kalshi Page" />
            </div>

            <PriceCanvasChart
              points={activeMarket.history_replay.points}
              isSimulated={activeMarket.history_replay.is_simulated}
              note={activeMarket.history_replay.note}
              ticker={activeMarket.ticker}
            />

            <div className="mt-3 rounded-lg bg-slate-50 p-2.5 text-[11px] text-slate-600 dark:bg-slate-950 dark:text-slate-400">
              <strong>Settlement Rule:</strong> {activeMarket.settlement_rule}
            </div>
          </div>

          <OrderBookPanel
            yesBids={activeMarket.orderbook_replay.yes_bids}
            noBids={activeMarket.orderbook_replay.no_bids}
            isSimulatedDepth={activeMarket.orderbook_replay.is_simulated_depth}
            note={activeMarket.orderbook_replay.note}
            onSelectPrice={(s, p) => {
              setSide(s);
              setPrice(p);
            }}
          />
        </div>

        {/* Right: Paper Order Ticket */}
        <div className="xl:col-span-3 space-y-4">
          <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-sm font-bold text-slate-900 dark:text-white">Paper Order Ticket</h3>
              <GateBadge tone="blue">DEMO SIM</GateBadge>
            </div>

            <div className="grid grid-cols-2 gap-1.5 rounded-lg bg-slate-100 p-1 text-xs font-bold dark:bg-slate-800">
              <button
                onClick={() => setSide('YES')}
                className={`rounded-md py-2 transition ${
                  side === 'YES' ? 'bg-emerald-600 text-white shadow-sm' : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                Buy YES
              </button>
              <button
                onClick={() => setSide('NO')}
                className={`rounded-md py-2 transition ${
                  side === 'NO' ? 'bg-rose-600 text-white shadow-sm' : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                Buy NO
              </button>
            </div>

            <div className="mt-3 space-y-3 text-xs">
              <div>
                <label className="mb-1 block font-medium text-slate-600 dark:text-slate-400">
                  Order Role (July 7, 2026 Fee Schedule)
                </label>
                <div className="grid grid-cols-2 gap-1.5">
                  <button
                    onClick={() => setRole('maker')}
                    className={`rounded-md border py-1.5 font-semibold ${
                      role === 'maker'
                        ? 'border-blue-500 bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300'
                        : 'border-slate-200 text-slate-600 dark:border-slate-700 dark:text-slate-300'
                    }`}
                  >
                    Maker (Resting)
                  </button>
                  <button
                    onClick={() => setRole('taker')}
                    className={`rounded-md border py-1.5 font-semibold ${
                      role === 'taker'
                        ? 'border-blue-500 bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300'
                        : 'border-slate-200 text-slate-600 dark:border-slate-700 dark:text-slate-300'
                    }`}
                  >
                    Taker (Cross)
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block font-medium text-slate-600 dark:text-slate-400">Limit Price ($)</label>
                  <input
                    type="number"
                    min="0.01"
                    max="0.99"
                    step="0.01"
                    value={price}
                    onChange={(e) => setPrice(Math.max(0.01, Math.min(0.99, Number(e.target.value) || 0.01)))}
                    className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono font-bold tabular-nums dark:border-slate-700 dark:bg-slate-950"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-slate-600 dark:text-slate-400">Contracts</label>
                  <input
                    type="number"
                    min="1"
                    max="1000"
                    value={contracts}
                    onChange={(e) => setContracts(Math.max(1, Math.round(Number(e.target.value) || 1)))}
                    className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono font-bold tabular-nums dark:border-slate-700 dark:bg-slate-950"
                  />
                </div>
              </div>

              {impliedAsk !== null && (
                <div className="flex justify-between text-[11px] text-slate-500">
                  <span>Implied Best YES Ask:</span>
                  <button className="font-mono font-semibold text-blue-600 hover:underline" onClick={() => { setSide('YES'); setPrice(impliedAsk); }}>
                    ${impliedAsk.toFixed(2)}
                  </button>
                </div>
              )}

              <div className="space-y-1.5 rounded-lg border border-slate-100 bg-slate-50 p-3 font-mono text-xs tabular-nums dark:border-slate-800 dark:bg-slate-950">
                <div className="flex justify-between"><span className="text-slate-500">Notional Cost</span><span>${notionalUsd.toFixed(2)}</span></div>
                <div className="flex justify-between"><span className="text-slate-500">Est. Fee ({role})</span><span className="text-amber-700 dark:text-amber-400">${feeUsd.toFixed(2)}</span></div>
                <div className="flex justify-between border-t border-slate-200 pt-1.5 font-bold dark:border-slate-800"><span>Total Debit</span><span>${totalCostUsd.toFixed(2)}</span></div>
                <div className="flex justify-between text-emerald-700 dark:text-emerald-400"><span>Max Payout</span><span>${maxPayoutUsd.toFixed(2)}</span></div>
              </div>

              <button
                onClick={submitPaperTrade}
                className="w-full rounded-lg bg-slate-900 py-2.5 text-xs font-bold text-white transition hover:bg-slate-800 dark:bg-blue-600 dark:hover:bg-blue-700"
              >
                Record Simulated {side} Order
              </button>
              <p className="text-[10px] leading-relaxed text-slate-500">
                Stored locally in browser (<code className="text-[9px]">localStorage</code>). Does NOT transmit real or live demo orders. Live Kalshi execution runs only via GitHub Actions with rotated Secrets.
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* Paper Blotter */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-sm font-bold text-slate-900 dark:text-white">
            Local Paper Order Blotter ({blotter.length})
          </h3>
          {blotter.length > 0 && (
            <button
              onClick={() => setBlotter([])}
              className="inline-flex items-center gap-1 text-xs font-medium text-rose-600 hover:underline"
            >
              <Trash2 className="h-3.5 w-3.5" /> Clear
            </button>
          )}
        </div>
        {blotter.length === 0 ? (
          <p className="py-4 text-center text-xs text-slate-500">
            No simulated paper orders yet. Click a price in the DOM ladder or submit the ticket above.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-[10px] uppercase text-slate-500 dark:border-slate-800">
                <tr>
                  <th className="py-2 pr-3">ID / Time</th>
                  <th className="py-2 pr-3">Ticker</th>
                  <th className="py-2 pr-3">Topic</th>
                  <th className="py-2 pr-3">Side / Role</th>
                  <th className="py-2 pr-3 text-right">Qty &times; Price</th>
                  <th className="py-2 pr-3 text-right">Fee</th>
                  <th className="py-2 text-right">Total Debit</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-mono tabular-nums dark:divide-slate-800">
                {blotter.map((t) => (
                  <tr key={t.id}>
                    <td className="py-2 pr-3">{t.id} <span className="text-slate-400">{t.createdAt}</span></td>
                    <td className="py-2 pr-3 font-sans font-semibold">{t.ticker}</td>
                    <td className="py-2 pr-3 font-sans text-slate-500">{t.category}</td>
                    <td className="py-2 pr-3">
                      <GateBadge tone={t.side === 'YES' ? 'emerald' : 'red'}>
                        {t.side} &bull; {t.role}
                      </GateBadge>
                    </td>
                    <td className="py-2 pr-3 text-right">{t.contracts} &times; ${t.price.toFixed(2)}</td>
                    <td className="py-2 pr-3 text-right text-amber-700 dark:text-amber-400">${t.feeUsd.toFixed(2)}</td>
                    <td className="py-2 text-right font-bold">${t.totalCostUsd.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
