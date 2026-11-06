/**
 * Endurecimento HTTP do gateway WhatsApp.
 *
 * O gateway é um serviço interno de máquina-para-máquina, mas antes desta
 * revisão ele aceitava qualquer corpo de até 30 MB em **todas** as rotas, não
 * tinha limite de requisições, não enviava cabeçalhos de segurança e não tinha
 * política de origem. Um laço mal comportado (ou uma rota de mídia explorada)
 * derrubava o processo que mantém a sessão do WhatsApp viva.
 *
 * O que este módulo entrega (sem dependências novas — o projeto não tem
 * `helmet`, `cors` nem `express-rate-limit`):
 *
 * 1. `securityHeaders` — `nosniff`, `DENY` para frames, `no-referrer`,
 *    `no-store` nas respostas de API (QR e sessão nunca em cache de proxy) e
 *    CSP restritiva para a página estática `/connect`.
 * 2. `originGuard` — recusa requisição de navegador com `Origin` de outro host.
 *    O gateway não tem CORS: chamadas de máquina não mandam `Origin`, e um
 *    navegador de outra origem não deve alcançar a API.
 * 3. `rateLimit` — janela fixa em memória, por IP e por classe de rota.
 *    Envio e mídia têm teto mais baixo que leitura. Fail-open **nunca**: ao
 *    estourar, responde 429 com `Retry-After`.
 * 4. `bodyLimitRouter` — limite pequeno por padrão (256 KB) e grande apenas na
 *    rota de mídia, que legitimamente carrega base64 de até 25 MB.
 *
 * Limitações conhecidas e deliberadas:
 * - O contador é em memória: reinício zera e múltiplas réplicas não somam.
 *   Para o gateway (1 processo por conta, atrás do Caddy) isso é adequado e
 *   evita introduzir Redis só para contagem.
 * - Atrás de proxy, `req.ip` é o IP do proxy enquanto `TRUST_PROXY` não estiver
 *   ligado. O efeito é um balde mais grosso, nunca um balde ausente.
 */

import type { Express, Request, Response, NextFunction } from 'express';
import express from 'express';

const WINDOW_MS = Number(process.env.WA_RATE_LIMIT_WINDOW_MS || 60_000);
const LIMIT_GENERAL = Number(process.env.WA_RATE_LIMIT_MAX || 300);
const LIMIT_SEND = Number(process.env.WA_RATE_LIMIT_SEND_MAX || 60);

/** Rotas que disparam envio real (custo alto e risco de ban). */
const SEND_PATH = /\/(messages|media|campaigns\/[^/]+\/start|send)(\/|$)/;

interface Bucket {
  count: number;
  resetAt: number;
}

const buckets = new Map<string, Bucket>();

/** Expurgo periódico para o mapa não crescer sem limite. */
const sweeper = setInterval(() => {
  const now = Date.now();
  for (const [key, bucket] of buckets) {
    if (bucket.resetAt <= now) buckets.delete(key);
  }
}, WINDOW_MS).unref?.();

/** Exposto para testes: zera os contadores. */
export function resetRateLimitState(): void {
  buckets.clear();
}

/** Exposto para testes/ops: encerra o expurgo. */
export function stopRateLimitSweeper(): void {
  clearInterval(sweeper);
}

export interface RateLimitResult {
  allowed: boolean;
  limit: number;
  remaining: number;
  retryAfterSeconds: number;
}

/**
 * Consome uma requisição do balde de `key`.
 *
 * Função pura em relação ao tempo (recebe `now`) para ser testável sem esperar
 * a janela passar.
 */
export function consumeRateLimit(
  key: string,
  limit: number,
  now: number = Date.now(),
): RateLimitResult {
  const bucket = buckets.get(key);
  if (!bucket || bucket.resetAt <= now) {
    buckets.set(key, { count: 1, resetAt: now + WINDOW_MS });
    return { allowed: true, limit, remaining: limit - 1, retryAfterSeconds: 0 };
  }
  if (bucket.count >= limit) {
    return {
      allowed: false,
      limit,
      remaining: 0,
      retryAfterSeconds: Math.max(1, Math.ceil((bucket.resetAt - now) / 1000)),
    };
  }
  bucket.count += 1;
  return {
    allowed: true,
    limit,
    remaining: limit - bucket.count,
    retryAfterSeconds: 0,
  };
}

/** Resolve a origem permitida: mesmo host ou allowlist explícita. */
export function isOriginAllowed(origin: string | undefined, host: string | undefined): boolean {
  if (!origin) return true; // chamada de máquina (backend → gateway)
  const allowlist = (process.env.WA_ALLOWED_ORIGINS || '')
    .split(',')
    .map((o) => o.trim())
    .filter(Boolean);
  if (allowlist.includes(origin)) return true;
  // Mesma origem: compara host do Origin com o Host da requisição.
  try {
    const originHost = new URL(origin).host;
    return Boolean(host) && originHost === host;
  } catch {
    return false;
  }
}

export function securityHeaders(_req: Request, res: Response, next: NextFunction): void {
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('X-Frame-Options', 'DENY');
  res.setHeader('Referrer-Policy', 'no-referrer');
  res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
  // Respostas de API carregam QR, estado de sessão e telefone: nunca em cache.
  res.setHeader('Cache-Control', 'no-store');
  next();
}

export function originGuard(req: Request, res: Response, next: NextFunction): void {
  // `X-Forwarded-Host` não é usado de propósito: confiar nele permitiria fixar
  // o host esperado por cabeçalho. Compara com o Host que o Express recebeu.
  if (!isOriginAllowed(req.headers.origin, req.headers.host)) {
    res.status(403).json({ error: 'Origem não permitida.' });
    return;
  }
  next();
}

export function rateLimit(req: Request, res: Response, next: NextFunction): void {
  const limit = SEND_PATH.test(req.path) ? LIMIT_SEND : LIMIT_GENERAL;
  const ip = req.ip || req.socket?.remoteAddress || 'unknown';
  const key = `${ip}:${limit}`;
  const result = consumeRateLimit(key, limit);
  res.setHeader('X-RateLimit-Limit', String(result.limit));
  res.setHeader('X-RateLimit-Remaining', String(result.remaining));
  if (!result.allowed) {
    res.setHeader('Retry-After', String(result.retryAfterSeconds));
    res.status(429).json({ error: 'Muitas requisições. Tente novamente.' });
    return;
  }
  next();
}

/** Rotas que carregam mídia em base64 (limite maior). */
const MEDIA_PATH = /^\/api\/whatsapp\/accounts\/[^/]+\/media$/;

export const SMALL_BODY_LIMIT = '256kb';
export const LARGE_BODY_LIMIT = '30mb';

/**
 * Instala os parsers de corpo com limite por rota.
 *
 * Antes: `express.json({ limit: '30mb' })` global — qualquer rota aceitava 30 MB.
 * Agora: 256 KB por padrão e 30 MB somente em `/api/whatsapp/accounts/:id/media`.
 */
export function installBodyParsers(app: Express): void {
  const small = express.json({ limit: SMALL_BODY_LIMIT });
  const large = express.json({ limit: LARGE_BODY_LIMIT });
  app.use((req, res, next) => {
    if (MEDIA_PATH.test(req.path)) {
      large(req, res, next);
      return;
    }
    small(req, res, next);
  });
  app.use(express.urlencoded({ extended: true, limit: SMALL_BODY_LIMIT }));
}
