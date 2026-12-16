/**
 * Optional Vercel Serverless Relay for Kalshi Demo API v2 (Node runtime).
 *
 * Security:
 * - Dormant by default; Zencoryx2 runs primarily on GitHub Pages + GitHub Actions.
 * - NEVER hardcode private keys; configure KALSHI_API_KEY_ID and KALSHI_PRIVATE_KEY
 *   in Vercel Project Environment Variables ONLY (never touch Zencoryx1 projects).
 * - Allowlist strictly read-only public/demo endpoints unless explicitly expanded.
 */
import crypto from 'node:crypto';

const DEMO_HOST = (process.env.KALSHI_BASE_URL || 'https://external-api.demo.kalshi.co/trade-api/v2').replace(/\/$/, '');
const ALLOWED_PATH_PREFIXES = ['/markets', '/events', '/series', '/portfolio/balance', '/portfolio/positions'];

function signEd25519(privateKeyPem: string, message: string): string {
  const key = crypto.createPrivateKey(privateKeyPem.replace(/\\n/g, '\n'));
  if (key.asymmetricKeyType === 'ed25519') {
    return crypto.sign(null, Buffer.from(message, 'utf8'), key).toString('base64');
  }
  return crypto
    .sign('sha256', Buffer.from(message, 'utf8'), {
      key,
      padding: crypto.constants.RSA_PKCS1_PSS_PADDING,
      saltLength: crypto.constants.RSA_PSS_SALTLEN_DIGEST,
    })
    .toString('base64');
}

export default async function handler(req: { query?: Record<string, string | string[]> }, res: { status: (code: number) => { json: (body: unknown) => void }; setHeader: (k: string, v: string) => void }) {
  res.setHeader('Cache-Control', 'no-store');
  const rawPath = String(Array.isArray(req.query?.path) ? req.query?.path[0] : req.query?.path || '/markets?series_ticker=KXNBAGAME&limit=20');
  const normalized = rawPath.startsWith('/') ? rawPath : `/${rawPath}`;
  const pathOnly = normalized.split('?')[0];

  if (!ALLOWED_PATH_PREFIXES.some((p) => pathOnly.startsWith(p))) {
    return res.status(403).json({ error: 'Endpoint not allowlisted on relay', pathOnly });
  }

  const headers: Record<string, string> = { Accept: 'application/json' };
  const needsAuth = pathOnly.startsWith('/portfolio/');
  if (needsAuth) {
    const keyId = process.env.KALSHI_API_KEY_ID;
    const privPem = process.env.KALSHI_PRIVATE_KEY;
    if (!keyId || !privPem) {
      return res.status(503).json({ error: 'Kalshi demo credentials not configured on relay env.' });
    }
    const ts = String(Date.now());
    const signPath = `/trade-api/v2${pathOnly}`;
    headers['KALSHI-ACCESS-KEY'] = keyId;
    headers['KALSHI-ACCESS-TIMESTAMP'] = ts;
    headers['KALSHI-ACCESS-SIGNATURE'] = signEd25519(privPem, `${ts}GET${signPath}`);
  }

  try {
    const upstream = await fetch(`${DEMO_HOST}${normalized}`, { method: 'GET', headers });
    const text = await upstream.text();
    let payload: unknown;
    try {
      payload = JSON.parse(text);
    } catch {
      payload = { raw: text };
    }
    return res.status(upstream.status).json({ host: DEMO_HOST, relayed: true, payload });
  } catch (err) {
    return res.status(502).json({ error: 'Upstream Kalshi fetch failed', detail: err instanceof Error ? err.message : String(err) });
  }
}
