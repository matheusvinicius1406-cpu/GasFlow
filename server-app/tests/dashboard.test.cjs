/**
 * Regressão do estado do Dashboard (F3.3.1).
 *
 * Cobre o caminho real dos dados: `parseDiagnostics` → helpers de estado e
 * texto usados pelo Dashboard. Nada aqui simula React: as funções são puras e
 * são exatamente as que a tela chama.
 *
 * Regra central: indisponibilidade de rede e resposta HTTP de erro são
 * classes distintas. Só a falha de rede pode dizer "O servidor não respondeu".
 */
const test = require('node:test')
const assert = require('node:assert/strict')

const { parseDiagnostics, safeReason } = require('../.test-build/diagnostics.js')
const {
  overallState,
  overallLabel,
  overallSentence,
  backendKpi,
  servicesEmptyView,
  latencyEmptyView,
} = require('../.test-build/dashboardState.js')

const CHECKED_AT = '2026-11-28T12:00:00.000Z'

function probe(status, data) {
  const ok = status !== null && status >= 200 && status < 300
  return { ok, status, data: ok ? data : null, error: ok ? null : `HTTP ${status}` }
}

function failure(status, error) {
  return { ok: false, status, data: null, error }
}

function payload(health, ready, latencyMs = 18) {
  return { checkedAt: CHECKED_AT, latencyMs, health, ready }
}

const HEALTHY_HEALTH = probe(200, { service: 'gasflow-backend', uptime_seconds: 98400 })
const HEALTHY_READY = probe(200, {
  status: 'ready',
  checks: { database: 'ok', whatsapp: 'ok' },
  uptime_seconds: 98400,
})

test('carregamento inicial: desconhecido, "Verificando" e frase de sondagem', () => {
  const diagnostics = { kind: 'loading' }

  assert.equal(overallState(diagnostics), 'unknown')
  assert.equal(overallLabel('unknown', diagnostics), 'Verificando')
  assert.equal(overallSentence('unknown', diagnostics), 'Sondando o servidor…')
  assert.deepEqual(backendKpi(diagnostics), {
    state: 'unknown',
    label: 'Verificando',
    hint: 'Aguardando a primeira sondagem',
  })
  assert.equal(servicesEmptyView(diagnostics).variant, 'loading')
})

test('falha de rede: "Sem conexão" e motivo real preservado', () => {
  const cases = [
    ['Servidor não encontrado', /Servidor não encontrado/],
    ['Servidor recusou a conexão', /Servidor recusou a conexão/],
    ['Tempo esgotado', /Tempo esgotado/],
    ['Falha de conexão segura: CA interna não confiável', /Falha de conexão segura/],
  ]

  for (const [message, expected] of cases) {
    const diagnostics = parseDiagnostics(payload(failure(null, message), failure(null, message), null))
    assert.equal(diagnostics.kind, 'error', message)
    assert.equal(diagnostics.failure.kind, 'network', message)
    assert.equal(diagnostics.failure.status, null, message)

    const state = overallState(diagnostics)
    assert.equal(state, 'down', message)
    assert.equal(overallLabel(state, diagnostics), 'Sem conexão', message)
    assert.match(overallSentence(state, diagnostics), expected, message)
    assert.match(overallSentence(state, diagnostics), /O servidor não respondeu/, message)
    assert.equal(backendKpi(diagnostics).label, 'Sem conexão', message)
    assert.equal(backendKpi(diagnostics).hint, message)
    assert.equal(servicesEmptyView(diagnostics).variant, 'error', message)
    assert.match(servicesEmptyView(diagnostics).detail, expected, message)
  }
})

test('HTTP 500 é erro interno do servidor, nunca "não respondeu"', () => {
  const diagnostics = parseDiagnostics(payload(failure(500, 'HTTP 500'), failure(500, 'HTTP 500'), 11))
  assert.equal(diagnostics.kind, 'error')
  assert.equal(diagnostics.failure.kind, 'server')
  assert.equal(diagnostics.failure.status, 500)

  assert.equal(overallState(diagnostics), 'down')
  assert.equal(overallLabel('down', diagnostics), 'Falha do servidor')
  assert.equal(overallSentence('down', diagnostics), 'O servidor respondeu com erro interno (HTTP 500).')
  assert.doesNotMatch(overallSentence('down', diagnostics), /não respondeu/i)
  assert.doesNotMatch(servicesEmptyView(diagnostics).detail, /não respondeu/i)
  assert.deepEqual(backendKpi(diagnostics), {
    state: 'down',
    label: 'Falha do servidor',
    hint: 'HTTP 500 · erro interno do servidor',
  })
})

test('gateway 502/503/504: origem indisponível, falha no gateway', () => {
  for (const status of [502, 503, 504]) {
    const diagnostics = parseDiagnostics(
      payload(failure(status, `HTTP ${status}`), failure(status, `HTTP ${status}`), 12),
    )
    assert.equal(diagnostics.kind, 'error', String(status))
    assert.equal(diagnostics.failure.kind, 'gateway', String(status))
    assert.equal(overallLabel('down', diagnostics), 'Origem indisponível', String(status))
    assert.equal(
      overallSentence('down', diagnostics),
      `O gateway respondeu HTTP ${status}: a origem não está disponível.`,
      String(status),
    )
    assert.doesNotMatch(overallSentence('down', diagnostics), /não respondeu/i, String(status))
    assert.equal(backendKpi(diagnostics).hint, `HTTP ${status} · origem indisponível`, String(status))
  }
})

test('proxy/gateway 520–530: origem indisponível, erro do proxy', () => {
  for (const status of [520, 522, 530]) {
    const diagnostics = parseDiagnostics(
      payload(failure(status, `HTTP ${status}`), failure(status, `HTTP ${status}`), 12),
    )
    assert.equal(diagnostics.failure.kind, 'gateway', String(status))
    assert.equal(overallLabel('down', diagnostics), 'Origem indisponível', String(status))
    assert.equal(
      overallSentence('down', diagnostics),
      `O proxy/gateway respondeu HTTP ${status}: erro de origem.`,
      String(status),
    )
    assert.doesNotMatch(overallSentence('down', diagnostics), /não respondeu/i, String(status))
  }
})

test('HTTP 401/403: acesso não autorizado, não falha de conexão', () => {
  for (const status of [401, 403]) {
    const diagnostics = parseDiagnostics(
      payload(failure(status, `HTTP ${status}`), failure(status, `HTTP ${status}`), 10),
    )
    assert.equal(diagnostics.failure.kind, 'auth', String(status))
    assert.equal(overallLabel('down', diagnostics), 'Acesso não autorizado', String(status))
    assert.equal(
      overallSentence('down', diagnostics),
      `O servidor respondeu HTTP ${status}: acesso não autorizado.`,
      String(status),
    )
    assert.doesNotMatch(overallSentence('down', diagnostics), /não respondeu/i, String(status))
  }
})

test('HTTP 404: endpoint de diagnóstico não encontrado', () => {
  const diagnostics = parseDiagnostics(payload(failure(404, 'HTTP 404'), failure(404, 'HTTP 404'), 9))
  assert.equal(diagnostics.failure.kind, 'endpoint')
  assert.equal(overallLabel('down', diagnostics), 'Endpoint não encontrado')
  assert.equal(
    overallSentence('down', diagnostics),
    'O servidor respondeu HTTP 404: endpoint de diagnóstico não encontrado.',
  )
  assert.equal(backendKpi(diagnostics).label, 'Endpoint não encontrado')
})

test('200 sem corpo de saúde: resposta incompatível, não "Operacional"', () => {
  const diagnostics = parseDiagnostics(payload(probe(200, null), probe(200, null)))
  assert.equal(diagnostics.kind, 'error')
  assert.equal(diagnostics.failure.kind, 'invalid')
  assert.equal(diagnostics.failure.status, 200)
  assert.equal(overallLabel('down', diagnostics), 'Resposta incompatível')
  assert.equal(
    overallSentence('down', diagnostics),
    'O servidor respondeu HTTP 200 com conteúdo incompatível com a API de saúde.',
  )
  assert.match(servicesEmptyView(diagnostics).title, /não disponíveis/)
  assert.doesNotMatch(overallSentence('down', diagnostics), /não respondeu/i)
})

test('readiness parcial: /health OK e /ready 502 vira "Atenção", nunca "Operacional"', () => {
  const diagnostics = parseDiagnostics(payload(HEALTHY_HEALTH, failure(502, 'HTTP 502'), 15))
  assert.equal(diagnostics.kind, 'ready')
  assert.equal(diagnostics.data.backend.failure, null)
  assert.equal(diagnostics.data.readiness, 'unknown')
  assert.equal(diagnostics.data.readinessFailure.kind, 'gateway')
  assert.equal(overallState(diagnostics), 'degraded')
  assert.equal(overallLabel('degraded', diagnostics), 'Atenção')
  assert.equal(
    overallSentence('degraded', diagnostics),
    'O backend respondeu, mas a readiness não pôde ser lida em GET /ready (HTTP 502).',
  )
})

test('/health 500 com /ready válido: falha do servidor com dados reais preservados', () => {
  const diagnostics = parseDiagnostics(payload(failure(500, 'HTTP 500'), HEALTHY_READY, 20))
  assert.equal(diagnostics.kind, 'ready')
  assert.equal(diagnostics.data.backend.state, 'down')
  assert.equal(diagnostics.data.backend.failure.kind, 'server')
  assert.equal(diagnostics.data.readiness, 'ready')
  assert.equal(diagnostics.data.checks.length, 2)
  assert.equal(overallState(diagnostics), 'down')
  assert.equal(overallLabel('down', diagnostics), 'Falha do servidor')
  assert.equal(overallSentence('down', diagnostics), 'O servidor respondeu com erro interno (HTTP 500).')
  assert.doesNotMatch(overallSentence('down', diagnostics), /não respondeu/i)
})

test('falha de dependência não é confundida com queda do backend', () => {
  const diagnostics = parseDiagnostics(
    payload(
      HEALTHY_HEALTH,
      probe(200, {
        status: 'degraded',
        checks: { database: 'ok', whatsapp: 'error: HTTP 502' },
        uptime_seconds: 98400,
      }),
    ),
  )
  assert.equal(diagnostics.kind, 'ready')
  assert.equal(diagnostics.data.backend.state, 'healthy')
  assert.equal(diagnostics.data.readiness, 'degraded')
  // Um check em falha é `down` no agregado, mas o backend respondeu: a tela
  // diz "Serviço em falha", nunca "Sem conexão".
  assert.equal(overallState(diagnostics), 'down')
  assert.equal(overallLabel('down', diagnostics), 'Serviço em falha')
  assert.match(overallSentence('down', diagnostics), /o backend continua respondendo/)
  const whatsapp = diagnostics.data.checks.find((check) => check.id === 'whatsapp')
  assert.equal(whatsapp.state, 'down')
  assert.equal(whatsapp.detail, 'HTTP 502')
})

test('backend conectado: estado real preservado', () => {
  const diagnostics = parseDiagnostics(payload(HEALTHY_HEALTH, HEALTHY_READY, 22))
  assert.equal(diagnostics.kind, 'ready')
  assert.equal(diagnostics.data.backend.state, 'healthy')
  assert.equal(diagnostics.data.backend.failure, null)
  assert.equal(diagnostics.data.readiness, 'ready')
  assert.equal(diagnostics.data.readinessFailure, null)
  assert.deepEqual(
    diagnostics.data.checks.map((check) => [check.id, check.state]),
    [
      ['database', 'healthy'],
      ['whatsapp', 'healthy'],
    ],
  )
  assert.equal(overallState(diagnostics), 'healthy')
  assert.equal(overallLabel('healthy', diagnostics), 'Operacional')
  assert.equal(
    overallSentence('healthy', diagnostics),
    'Backend, banco de dados e serviços monitorados responderam dentro do esperado.',
  )
  assert.deepEqual(backendKpi(diagnostics), {
    state: 'healthy',
    label: null,
    hint: 'HTTP 200 · resposta de GET /health',
  })
})

test('readiness aceita ready/degraded e equivalentes ok/healthy', () => {
  for (const status of ['ready', 'ok', 'healthy']) {
    const diagnostics = parseDiagnostics(
      payload(HEALTHY_HEALTH, probe(200, { status, checks: { database: 'ok' } })),
    )
    assert.equal(diagnostics.kind, 'ready')
    assert.equal(diagnostics.data.readiness, 'ready', status)
    assert.equal(overallState(diagnostics), 'healthy', status)
  }
  const degraded = parseDiagnostics(
    payload(HEALTHY_HEALTH, probe(200, { status: 'degraded', checks: { database: 'ok' } })),
  )
  assert.equal(degraded.data.readiness, 'degraded')
  const unknown = parseDiagnostics(
    payload(HEALTHY_HEALTH, probe(200, { status: 'starting', checks: {} })),
  )
  assert.equal(unknown.data.readiness, 'unknown')
  // Readiness não reportada não pode virar "Operacional".
  assert.equal(overallState(unknown), 'degraded')
  assert.equal(overallLabel('degraded', unknown), 'Atenção')
})

test('readiness sem serviços reportados não inventa linhas', () => {
  const diagnostics = parseDiagnostics(
    payload(HEALTHY_HEALTH, probe(200, { status: 'ready', checks: {}, uptime_seconds: 98400 })),
  )
  assert.equal(diagnostics.kind, 'ready')
  assert.deepEqual(diagnostics.data.checks, [])
  const empty = servicesEmptyView(diagnostics)
  assert.equal(empty.variant, 'empty')
  assert.equal(empty.title, 'Nenhum serviço reportado')
})

test('latência sem medições reais não é estimada', () => {
  assert.match(latencyEmptyView(0).description, /Nenhum valor é estimado/)
  assert.match(latencyEmptyView(1).description, /segunda leitura/)
})

test('motivo é sanitizado: DSN, senha, token e caminho interno não chegam à tela', () => {
  const leaks = [
    'connect failed postgres://gasflow:s3nh4@db.local:5432/gasflow',
    'password=abc123 rejected',
    'Authorization: Bearer eyJhbGciOi',
    'C:\\Users\\mathe\\gasflow\\config.json',
    '/home/mathe/gasflow/.env',
  ]
  for (const leak of leaks) {
    const diagnostics = parseDiagnostics(payload(failure(null, leak), failure(null, leak), null))
    assert.equal(diagnostics.kind, 'error', leak)
    assert.equal(diagnostics.failure.kind, 'network', leak)
    assert.doesNotMatch(diagnostics.failure.reason, /s3nh4|abc123|eyJhbGci|mathe|gasflow\/\.env/i, leak)
    assert.doesNotMatch(overallSentence('down', diagnostics), /s3nh4|abc123|eyJhbGci|mathe/i, leak)
    assert.doesNotMatch(servicesEmptyView(diagnostics).detail, /s3nh4|abc123|eyJhbGci|mathe/i, leak)
  }
  // Motivos legítimos continuam sendo exibidos.
  assert.equal(safeReason('Servidor não encontrado'), 'Servidor não encontrado')
  assert.equal(safeReason('HTTP 502'), 'HTTP 502')
  assert.equal(safeReason('Tempo esgotado'), 'Tempo esgotado')
})

test('falha local da ponte não é atribuída ao servidor', () => {
  const diagnostics = {
    kind: 'error',
    failure: { kind: 'internal', status: null, reason: 'Ponte do Electron indisponível.' },
  }
  assert.equal(overallLabel('down', diagnostics), 'Diagnóstico indisponível')
  assert.equal(
    overallSentence('down', diagnostics),
    'Falha local na ponte do aplicativo: Ponte do Electron indisponível.',
  )
  assert.doesNotMatch(overallSentence('down', diagnostics), /O servidor não respondeu/)
})
