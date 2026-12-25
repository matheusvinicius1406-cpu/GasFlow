/**
 * Testes de UI (funções puras) da Onda 7: indicadores de TLS no diagnóstico.
 */
const test = require('node:test')
const assert = require('node:assert/strict')
const { parseDiagnostics, parseTls } = require('../.test-build/diagnostics.js')

const HEALTHY_HEALTH = { ok: true, status: 200, data: { status: 'healthy' }, error: null }
const HEALTHY_READY = {
  ok: true,
  status: 200,
  data: { status: 'ready', checks: { database: 'ok' } },
  error: null,
}

test('parseTls normaliza URL, validade, SAN e origem da CA', () => {
  const tls = parseTls({
    checkedAt: '2026-12-25T12:00:00.000Z',
    url: 'https://gasflow.home/algum/caminho?x=1',
    host: 'gasflow.home',
    port: 443,
    applicable: true,
    authorized: true,
    status: 'valid',
    protocol: 'TLSv1.3',
    cipher: 'TLS_AES_256_GCM_SHA384',
    caSource: 'environment',
    certificate: {
      subject: 'CN=gasflow.home',
      issuer: 'CN=GasFlow Local CA',
      san: ['DNS:gasflow.home', 'IP Address:192.168.0.10'],
      validFrom: '2026-10-01T00:00:00.000Z',
      validTo: '2031-10-01T00:00:00.000Z',
      daysRemaining: 1741,
      fingerprint256: 'AA:BB:CC',
    },
    failure: null,
  })
  assert.equal(tls.url, 'https://gasflow.home')
  assert.equal(tls.status, 'valid')
  assert.equal(tls.authorized, true)
  assert.equal(tls.caSource, 'environment')
  assert.equal(tls.protocol, 'TLSv1.3')
  assert.equal(tls.checkedAt instanceof Date, true)
  assert.equal(tls.certificate.validTo instanceof Date, true)
  assert.equal(tls.certificate.daysRemaining, 1741)
  assert.deepEqual(tls.certificate.san, ['DNS:gasflow.home', 'IP Address:192.168.0.10'])
  assert.equal(tls.failure, null)
})

test('parseTls não expõe credenciais nem URLs completas', () => {
  const withCreds = parseTls({ url: 'https://user:senha@host.local/path', status: 'valid' })
  assert.equal(withCreds.url, null)
  const notHttp = parseTls({ url: 'file:///etc/passwd' })
  assert.equal(notHttp.url, null)
  const unsafeFailure = parseTls({
    failure: 'falha em https://host.local/?token=segredo123',
    status: 'invalid',
  })
  assert.equal(unsafeFailure.failure, null)
})

test('parseTls trata HTTP loopback como não aplicável e dados ausentes sem lançar', () => {
  const http = parseTls({
    applicable: false,
    authorized: false,
    status: 'not_applicable',
    failure: 'Conexão HTTP em loopback — TLS não se aplica.',
  })
  assert.equal(http.applicable, false)
  assert.equal(http.status, 'not_applicable')
  assert.match(http.failure, /HTTP/)
  assert.equal(parseTls('texto'), null)
  assert.equal(parseTls(null), null)
  assert.equal(parseTls([]), null)
})

test('parseDiagnostics inclui TLS quando presente e mantém null em ponte antiga', () => {
  const base = {
    checkedAt: '2026-12-25T12:00:00.000Z',
    latencyMs: 12,
    health: HEALTHY_HEALTH,
    ready: HEALTHY_READY,
  }
  const legacy = parseDiagnostics(base)
  assert.equal(legacy.kind, 'ready')
  assert.equal(legacy.data.tls, null)

  const withTls = parseDiagnostics({
    ...base,
    tls: {
      checkedAt: '2026-12-25T12:00:00.000Z',
      url: 'https://gasflow.home',
      host: 'gasflow.home',
      port: 443,
      applicable: true,
      authorized: false,
      status: 'invalid',
      protocol: null,
      cipher: null,
      caSource: 'none',
      certificate: null,
      failure: 'CA interna não confiável — configure GASFLOW_SERVER_CA_PATH ou instale a CA.',
    },
  })
  assert.equal(withTls.kind, 'ready')
  assert.equal(withTls.data.tls.url, 'https://gasflow.home')
  assert.equal(withTls.data.tls.status, 'invalid')
  assert.match(withTls.data.tls.failure, /CA interna não confiável/)
})
