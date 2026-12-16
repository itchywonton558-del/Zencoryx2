// Exact July 7, 2026 Kalshi Fee Schedule math + Gaussian copula helper (browser-side)
import type { MarketHistoryPoint, OrderLevel } from '../types';

export const SERIES_MULTIPLIERS: Record<string, [number, number]> = {
  KXNBA: [1, 1],
  KXNBAGAME: [1, 1],
  KXNBASPREAD: [1, 1],
  KXNBATOTAL: [1, 1],
  KXNBATEAMTOTAL: [1, 1],
  KXMVE: [2, 1],
  KXBTCY: [0, 0],
  KXETHY: [0, 0],
  KXFEDDECISION: [1, 1],
};

export function getFeeMultipliers(ticker: string): [number, number] {
  const prefix = ticker.toUpperCase().split('-')[0];
  return SERIES_MULTIPLIERS[prefix] ?? [0, 1];
}

export function roundUp(value: number, increment = 0.01): number {
  if (value <= 0) return 0;
  const steps = Math.ceil((value - 1e-12) / increment);
  const decimals = increment < 0.001 ? 4 : 2;
  return Number((steps * increment).toFixed(decimals));
}

export function calculateKalshiFee(
  price: number,
  contracts: number,
  role: 'taker' | 'maker',
  ticker: string,
  centicent = false,
): number {
  if (price <= 0 || price >= 1 || contracts <= 0) return 0;
  const [makerM, takerM] = getFeeMultipliers(ticker);
  const m = role === 'taker' ? takerM : makerM;
  if (m === 0) return 0;
  const rate = role === 'taker' ? 0.07 : 0.0175;
  return roundUp(m * rate * contracts * price * (1 - price), centicent ? 0.0001 : 0.01);
}

export function computeImpliedAsk(noBids: OrderLevel[]): number | null {
  if (!noBids.length) return null;
  const bestNo = Math.max(...noBids.map((l) => l.price));
  return Number((1 - bestNo).toFixed(2));
}

export interface PriceJump {
  index: number;
  point: MarketHistoryPoint;
  prevPrice: number;
  delta: number;
}

export function detectPriceJumps(points: MarketHistoryPoint[], threshold = 0.10): PriceJump[] {
  const jumps: PriceJump[] = [];
  for (let i = 1; i < points.length; i += 1) {
    const delta = Number((points[i].price - points[i - 1].price).toFixed(4));
    if (Math.abs(delta) >= threshold) {
      jumps.push({ index: i, point: points[i], prevPrice: points[i - 1].price, delta });
    }
  }
  return jumps;
}

function erf(x: number): number {
  const sign = x < 0 ? -1 : 1;
  const ax = Math.abs(x);
  const t = 1 / (1 + 0.3275911 * ax);
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-ax * ax);
  return sign * y;
}

function normCdf(x: number): number {
  return 0.5 * (1 + erf(x / Math.SQRT2));
}

function normPpf(p: number): number {
  const clamped = Math.max(1e-5, Math.min(1 - 1e-5, p));
  const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239];
  const b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572];
  const c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
  const d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
  const plow = 0.02425;
  const phigh = 1 - plow;
  if (clamped < plow) {
    const q = Math.sqrt(-2 * Math.log(clamped));
    return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
  }
  if (clamped > phigh) {
    const q = Math.sqrt(-2 * Math.log(1 - clamped));
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
  }
  const q = clamped - 0.5;
  const r = q * q;
  return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
}

export function copulaJointProb(p1: number, p2: number, rho: number): { naive: number; correlated: number; lift: number } {
  const h = normPpf(p1);
  const k = normPpf(p2);
  const rClamped = Math.max(-0.99, Math.min(0.99, rho));
  const base = normCdf(h) * normCdf(k);
  if (rClamped === 0) return { naive: p1 * p2, correlated: p1 * p2, lift: 0 };
  const n = 48;
  const dr = rClamped / n;
  let sum = 0;
  for (let i = 0; i <= n; i += 1) {
    const r = i * dr;
    const denom = Math.sqrt(1 - r * r);
    const val = Math.exp(-(h * h - 2 * r * h * k + k * k) / (2 * (1 - r * r))) / (2 * Math.PI * denom);
    sum += (i === 0 || i === n ? 1 : i % 2 === 1 ? 4 : 2) * val;
  }
  const correlated = Math.max(0, Math.min(1, base + (dr / 3) * sum));
  const naive = p1 * p2;
  return { naive, correlated, lift: correlated - naive };
}

export function exportCsv(filename: string, headers: string[], rows: (string | number | boolean | null | undefined)[][]): void {
  const escape = (v: unknown): string => {
    const s = v === null || v === undefined ? '' : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const csv = [headers.map(escape).join(','), ...rows.map((r) => r.map(escape).join(','))].join('\n');
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
