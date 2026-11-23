/**
 * Testes do endurecimento HTTP do gateway (§4.5).
 *
 * O gateway é interno, mas antes aceitava 30 MB em qualquer rota, sem limite de
 * requisições, sem cabeçalhos de segurança e sem política de origem. Estes
 * testes fixam as garantias atuais.
 */

import { describe, it, before, after } from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import type { AddressInfo } from 'node:net';

import {
  consumeRateLimit,
  isOriginAllowed,
  resetRateLimitState,
  stopRateLimitSweeper,
  installBodyParsers,
  originGuard,
  rateLimit,
  securityHeaders,
} from '../src/http-security';

function buildApp() {
  const app = express();
  app.use(securityHeaders);
  app.use(originGuard);
  app.use(rateLimit);
  installBodyParsers(app);
  app.post('/api/whatsapp/accounts/primary/messages', (req, res) => {
    res.json({ ok: true, size: JSON.stringify(req.body ?? {}).length });
  });
  app.post('/api/whatsapp/accounts/primary/media', (req, res) => {
    res.json({ ok: true, size: JSON.stringify(req.body ?? {}).length });
  });
  app.get('/api/whatsapp/status', (_req, res) => {
    res.json({ ok: true });
  });
  return app;
}

describe('HTTP security — cabeçalhos', () => {
  let server: ReturnType<ReturnType<typeof buildApp>['listen']>;
  let base: string;

  before(async () => {
    const app = buildApp();
    server = app.listen(0);
    await new Promise<void>((resolve) => server.once('listening', () => resolve()));
    const { port } = server.address() as AddressInfo;
    base = `http://127.0.0.1:${port}`;
  });

  after(() => {
    server.close();
    stopRateLimitSweeper();
  });

  it('envia nosniff, DENY e no-store nas respostas de API', async () => {
    const res = await fetch(`${base}/api/whatsapp/status`);
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('x-content-type-options'), 'nosniff');
    assert.equal(res.headers.get('x-frame-options'), 'DENY');
    assert.equal(res.headers.get('referrer-policy'), 'no-referrer');
    assert.equal(res.headers.get('cache-control'), 'no-store');
  });

  it('expõe X-RateLimit-Limit e Remaining', async () => {
    const res = await fetch(`${base}/api/whatsapp/status`);
    assert.ok(Number(res.headers.get('x-ratelimit-limit')) > 0);
    assert.ok(res.headers.get('x-ratelimit-remaining') !== null);
  });
});

describe('HTTP security — política de origem', () => {
  it('aceita chamada de máquina (sem Origin)', () => {
    assert.equal(isOriginAllowed(undefined, 'gateway:3000'), true);
  });

  it('aceita mesma origem', () => {
    assert.equal(isOriginAllowed('https://gasflow.home', 'gasflow.home'), true);
  });

  it('recusa origem estrangeira', () => {
    assert.equal(isOriginAllowed('https://evil.example', 'gasflow.home'), false);
  });

  it('recusa Origin malformado', () => {
    assert.equal(isOriginAllowed('not-a-url', 'gasflow.home'), false);
  });

  it('respeita allowlist explícita', () => {
    const previous = process.env.WA_ALLOWED_ORIGINS;
    process.env.WA_ALLOWED_ORIGINS = 'https://painel.gasflow.home';
    try {
      assert.equal(isOriginAllowed('https://painel.gasflow.home', 'gateway:3000'), true);
      assert.equal(isOriginAllowed('https://outro.gasflow.home', 'gateway:3000'), false);
    } finally {
      if (previous === undefined) delete process.env.WA_ALLOWED_ORIGINS;
      else process.env.WA_ALLOWED_ORIGINS = previous;
    }
  });

  it('middleware responde 403 para Origin estrangeiro', async () => {
    const app = buildApp();
    const server = app.listen(0);
    await new Promise<void>((resolve) => server.once('listening', () => resolve()));
    const { port } = server.address() as AddressInfo;
    try {
      const res = await fetch(`http://127.0.0.1:${port}/api/whatsapp/status`, {
        headers: { origin: 'https://evil.example' },
      });
      assert.equal(res.status, 403);
    } finally {
      server.close();
    }
  });
});

describe('HTTP security — rate limit', () => {
  before(() => resetRateLimitState());

  it('permite até o limite e então recusa', () => {
    const now = 1_000_000;
    const limit = 3;
    const results = [1, 2, 3, 4].map(() => consumeRateLimit('k1', limit, now));
    assert.deepEqual(
      results.map((r) => r.allowed),
      [true, true, true, false],
    );
    assert.equal(results[3].retryAfterSeconds > 0, true);
  });

  it('reabre o balde quando a janela expira', () => {
    resetRateLimitState();
    const limit = 1;
    assert.equal(consumeRateLimit('k2', limit, 1000).allowed, true);
    assert.equal(consumeRateLimit('k2', limit, 1500).allowed, false);
    // janela de 60s por default
    assert.equal(consumeRateLimit('k2', limit, 1000 + 60_001).allowed, true);
  });

  it('isola baldes por chave (IP/limite)', () => {
    resetRateLimitState();
    assert.equal(consumeRateLimit('ip-a:10', 1, 2000).allowed, true);
    assert.equal(consumeRateLimit('ip-b:10', 1, 2000).allowed, true);
    assert.equal(consumeRateLimit('ip-a:10', 1, 2000).allowed, false);
  });

  it('envio tem teto menor que leitura (429 com Retry-After)', async () => {
    resetRateLimitState();
    const app = buildApp();
    const server = app.listen(0);
    await new Promise<void>((resolve) => server.once('listening', () => resolve()));
    const { port } = server.address() as AddressInfo;
    const url = `http://127.0.0.1:${port}/api/whatsapp/accounts/primary/messages`;
    try {
      // WA_RATE_LIMIT_SEND_MAX default = 60. Estoura com folga.
      let lastStatus = 0;
      let hit429 = false;
      for (let i = 0; i < 80; i += 1) {
        const res = await fetch(url, {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: '{}',
        });
        lastStatus = res.status;
        if (res.status === 429) {
          hit429 = true;
          assert.ok(Number(res.headers.get('retry-after')) > 0);
          break;
        }
      }
      assert.equal(hit429, true, `esperava 429 no envio, último status ${lastStatus}`);
    } finally {
      server.close();
    }
  });
});

describe('HTTP security — limite de corpo por rota', () => {
  let server: ReturnType<ReturnType<typeof buildApp>['listen']>;
  let base: string;

  before(async () => {
    resetRateLimitState();
    const app = buildApp();
    server = app.listen(0);
    await new Promise<void>((resolve) => server.once('listening', () => resolve()));
    const { port } = server.address() as AddressInfo;
    base = `http://127.0.0.1:${port}`;
  });

  after(() => server.close());

  it('rota comum rejeita corpo acima de 256 KB', async () => {
    const big = 'x'.repeat(400 * 1024);
    const res = await fetch(`${base}/api/whatsapp/accounts/primary/messages`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ texto: big }),
    });
    assert.equal(res.status, 413);
  });

  it('rota de mídia aceita corpo grande', async () => {
    const big = 'x'.repeat(400 * 1024);
    const res = await fetch(`${base}/api/whatsapp/accounts/primary/media`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ data: big }),
    });
    assert.equal(res.status, 200);
  });
});
