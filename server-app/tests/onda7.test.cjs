/**
 * Testes da Onda 7 — GasFlow Server (TLS, auditoria, replay/lock, auth expirada).
 *
 * Módulos puros do processo principal, sem Electron. Servidores HTTPS locais
 * usam certificados autoassinados efêmeros (fixtures de teste).
 */
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const https = require('node:https')

const { probeTls, describeCertificate, mapTlsFailure } = require('../dist/main/tls-info.js')
const { LocalAuditLog, redactAuditDetail } = require('../dist/main/audit-log.js')
const { MutationGuard, withTimeout } = require('../dist/main/mutation-guard.js')
const { shouldAttemptSessionRefresh } = require('../dist/main/auth-policy.js')
const { certA, keyA, certB, keyB } = require('./fixtures/tls-fixture.cjs')

function noCa() {
  return { pem: null, source: 'none', path: null, error: null }
}

function caState(pem) {
  return { pem, source: 'environment', path: 'fixture-teste.pem', error: null }
}

function startHttps(cert, key) {
  return new Promise((resolve, reject) => {
    const server = https.createServer({ cert, key }, (_req, res) => {
      res.writeHead(200, { 'content-type': 'text/plain' })
      res.end('ok')
    })
    server.once('error', reject)
    server.listen(0, '127.0.0.1', () => {
      resolve({ server, port: server.address().port })
    })
  })
}

function closeServer(server) {
  return new Promise((resolve) => server.close(() => resolve()))
}

test('probeTls aceita certificado confiável quando a CA é somada às raízes', async () => {
  const { server, port } = await startHttps(certA, keyA)
  try {
    const result = await probeTls(`https://127.0.0.1:${port}`, caState(certA), {
      timeoutMs: 4000,
    })
    assert.equal(result.applicable, true)
    assert.equal(result.authorized, true)
    assert.equal(result.status, 'valid')
    assert.equal(result.url, `https://127.0.0.1:${port}`)
    assert.equal(result.host, '127.0.0.1')
    assert.equal(result.port, port)
    assert.equal(result.caSource, 'environment')
    assert.equal(result.failure, null)
    assert.match(result.protocol, /^TLS/)
    assert.ok(result.cipher)
    assert.equal(result.checkedAt !== '', true)
    assert.ok(result.certificate)
    assert.match(result.certificate.subject, /CN=127\.0\.0\.1/)
    assert.match(result.certificate.issuer, /CN=127\.0\.0\.1/)
    assert.equal(result.certificate.san.some((item) => item.includes('127.0.0.1')), true)
    assert.ok(Date.parse(result.certificate.validFrom))
    assert.ok(Date.parse(result.certificate.validTo))
    assert.equal(result.certificate.daysRemaining > 0, true)
    assert.ok(result.certificate.fingerprint256)
    // Nada de material privado no diagnóstico.
    assert.equal(JSON.stringify(result).includes('PRIVATE KEY'), false)
  } finally {
    await closeServer(server)
  }
})

test('probeTls não aceita certificado autoassinado sem CA (sem bypass)', async () => {
  const { server, port } = await startHttps(certA, keyA)
  try {
    const result = await probeTls(`https://127.0.0.1:${port}`, noCa(), { timeoutMs: 4000 })
    assert.equal(result.authorized, false)
    assert.equal(result.status, 'invalid')
    assert.match(result.failure, /CA interna não confiável/)
    assert.match(result.failure, /GASFLOW_SERVER_CA_PATH/)
  } finally {
    await closeServer(server)
  }
})

test('probeTls rejeita hostname fora do certificado mesmo com CA confiável', async () => {
  // certB cobre apenas DNS:localhost; conectar por 127.0.0.1 é mismatch de SAN.
  const { server, port } = await startHttps(certB, keyB)
  try {
    const result = await probeTls(`https://127.0.0.1:${port}`, caState(certB), {
      timeoutMs: 4000,
    })
    assert.equal(result.authorized, false)
    assert.equal(result.status, 'invalid')
    assert.match(result.failure, /Hostname fora do certificado/)
    assert.equal(JSON.stringify(result).includes('PRIVATE KEY'), false)
  } finally {
    await closeServer(server)
  }
})

test('probeTls informa HTTP loopback como não aplicável e CA inválida sem tocar a rede', async () => {
  const http = await probeTls('http://127.0.0.1:8000', noCa())
  assert.equal(http.applicable, false)
  assert.equal(http.status, 'not_applicable')
  assert.equal(http.authorized, false)

  const invalidCa = await probeTls('https://gasflow.home', {
    pem: null,
    source: 'environment',
    path: 'x.pem',
    error: 'Arquivo de CA interna não contém um certificado PEM válido.',
  })
  assert.equal(invalidCa.status, 'invalid')
  assert.match(invalidCa.failure, /CA interna configurada não pôde ser usada/)

  const invalidUrl = await probeTls('nao-e-url', noCa())
  assert.equal(invalidUrl.authorized, false)
  assert.equal(invalidUrl.applicable, false)
})

test('describeCertificate e mapTlsFailure produzem dados seguros e limitados', () => {
  const cert = describeCertificate(
    {
      raw: Buffer.from('x'),
      subject: { CN: 'gasflow.home', O: 'GasFlow' },
      issuer: { CN: 'GasFlow Local CA' },
      subjectaltname: 'DNS:gasflow.home, IP Address:192.168.0.10',
      valid_from: 'Jan  1 00:00:00 2026 GMT',
      valid_to: 'Jan  1 00:00:00 2030 GMT',
      fingerprint256: 'AA:BB:CC',
    },
    Date.parse('2029-12-31T00:00:00Z'),
  )
  assert.match(cert.subject, /CN=gasflow\.home/)
  assert.match(cert.issuer, /CN=GasFlow Local CA/)
  assert.deepEqual(cert.san, ['DNS:gasflow.home', 'IP Address:192.168.0.10'])
  assert.equal(cert.daysRemaining, 1)
  assert.equal(describeCertificate({}, 0), null)
  assert.equal(describeCertificate(null, 0), null)

  assert.match(mapTlsFailure({ code: 'CERT_HAS_EXPIRED' }), /expirado/)
  assert.match(mapTlsFailure({ code: 'ERR_TLS_CERT_ALTNAME_INVALID' }), /Hostname/)
  assert.match(mapTlsFailure({ code: 'ECONNREFUSED' }), /recusada/)
  assert.equal(
    mapTlsFailure({ code: 'QUALQUER', message: 'stack com senha secreta' }),
    'Falha ao validar TLS.',
  )
})

test('auditoria local é append-only, redigida e tolera linhas corrompidas', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'gasflow-audit-'))
  const file = path.join(dir, 'audit-log.jsonl')
  try {
    const log = new LocalAuditLog(file)
    const entry = log.append({
      action: 'auth.login',
      outcome: 'error',
      actor: 'admin',
      detail: {
        username: 'admin',
        password: 'segredo123',
        token: 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.assinatura',
      },
      timestamp: '2026-12-25T12:00:00.000Z',
    })
    assert.equal(entry.action, 'auth.login')
    assert.equal(entry.outcome, 'error')
    log.append({
      action: 'config.set',
      outcome: 'ok',
      detail: 'https://usuario:senha-secreta@host.local com Authorization: Bearer abc123',
      timestamp: '2026-12-25T12:01:00.000Z',
    })
    log.append({
      action: 'auth.login',
      outcome: 'denied',
      detail: 'Bearer eyJabc.def.ghi e token=topsecret',
    })

    const raw = fs.readFileSync(file, 'utf8')
    assert.equal(raw.includes('segredo123'), false)
    assert.equal(raw.includes('senha-secreta'), false)
    assert.equal(raw.includes('eyJhbGci'), false)
    assert.equal(raw.includes('abc123'), false)
    assert.equal(raw.includes('topsecret'), false)
    const lines = raw.trim().split('\n')
    assert.equal(lines.length, 3)

    // Append-only: novo evento acrescenta linha, não reescreve as anteriores.
    const before = fs.readFileSync(file, 'utf8')
    log.append({ action: 'auth.logout', outcome: 'ok', detail: 'logout' })
    const after = fs.readFileSync(file, 'utf8')
    assert.equal(after.startsWith(before), true)
    assert.equal(after.trim().split('\n').length, 4)

    // Linha corrompida não derruba a leitura.
    fs.appendFileSync(file, '{quebrado\n', 'utf8')
    const tail = log.tail(2)
    assert.equal(tail.length, 1)
    assert.equal(tail[0].action, 'auth.logout')
    assert.equal(log.tail(3).length, 2)
    assert.equal(log.tail(1000).length, 4)
    assert.equal(log.tail(-5).length, 0)

    assert.match(redactAuditDetail('Authorization: Bearer eyJx.y.z'), /^<redacted>/)
    assert.equal(redactAuditDetail(undefined), '')
  } finally {
    fs.rmSync(dir, { recursive: true, force: true })
  }
})

test('MutationGuard serializa ação em andamento e aplica cooldown/anti-replay', async () => {
  let now = 1000
  const guard = new MutationGuard(1000, () => now)
  let release
  const first = guard.run('config:set', () => new Promise((resolve) => (release = resolve)))
  const concurrent = await guard.run('config:set', () => 'nunca')
  assert.equal(concurrent.ok, false)
  assert.match(concurrent.error, /andamento/)

  release({ ok: true })
  const firstResult = await first
  assert.equal(firstResult.ok, true)

  const replay = await guard.run('config:set', () => 'nunca')
  assert.equal(replay.ok, false)
  assert.match(replay.error, /Aguarde/)
  assert.equal(replay.retryAfterMs, 1000)

  // Outra ação não é bloqueada pelo cooldown desta.
  const other = await guard.run('auth:logout', () => 'saiu')
  assert.equal(other.ok, true)

  now += 1000
  const again = await guard.run('config:set', () => 'ok')
  assert.equal(again.ok, true)
})

test('withTimeout rejeita com mensagem fixa e libera o timer ao concluir', async () => {
  assert.equal(await withTimeout(Promise.resolve('ok'), 1000), 'ok')
  await assert.rejects(
    () => withTimeout(new Promise(() => {}), 15, 'Tempo esgotado ao testar.'),
    /Tempo esgotado ao testar\./,
  )
})

test('renovação de sessão só ocorre em 401 com refresh token do cofre', () => {
  assert.equal(
    shouldAttemptSessionRefresh({ status: 401, envTokenPresent: false, hasRefreshToken: true }),
    true,
  )
  assert.equal(
    shouldAttemptSessionRefresh({ status: 401, envTokenPresent: true, hasRefreshToken: true }),
    false,
  )
  assert.equal(
    shouldAttemptSessionRefresh({ status: 401, envTokenPresent: false, hasRefreshToken: false }),
    false,
  )
  assert.equal(
    shouldAttemptSessionRefresh({ status: 403, envTokenPresent: false, hasRefreshToken: true }),
    false,
  )
  assert.equal(
    shouldAttemptSessionRefresh({ status: 200, envTokenPresent: false, hasRefreshToken: true }),
    false,
  )
})
