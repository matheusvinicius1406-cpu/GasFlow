/**
 * Regressão da visão consolidada (F3.4) no cliente Electron.
 *
 * Testa as funções puras que o `useServerData` e o Dashboard chamam:
 * classificação HTTP, estado operacional, métricas parciais e backups.
 * Não substitui os 17 testes de estado do Dashboard (F3.3.1) nem os 19 da F2.
 */
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')

const {
  classifyOverview,
  overviewOperational,
  resourceRows,
  backupsView,
  formatBytes,
} = require('../.test-build/overviewResult.js')

const READY = {
  generated_at: '2026-11-28T17:21:46Z',
  backend: { status: 'healthy', version: '1.1.7', uptime_seconds: 125.4, source: 'GET /health' },
  services: [],
  database: { status: 'healthy', engine: 'postgresql', latency_ms: 2, measured_at: '2026-11-28T17:21:46Z' },
  backups: { status: 'unknown', destinations: [], history: [], reason: 'Sem metadados.' },
  monitoring: {
    cpu: { percent: 38.1, cores: 3, source: 'prometheus/node-exporter', measured_at: '2026-11-28T17:21:46Z', scope: 'wsl2' },
    memory: {
      total_bytes: 6214758400,
      used_bytes: 1479397376,
      available_bytes: 4735361024,
      percent: 23.8,
      source: 'prometheus/node-exporter',
      measured_at: '2026-11-28T17:21:46Z',
      scope: 'wsl2',
    },
    storage: {
      volume: '/dev/sdd',
      total_bytes: 1081101176832,
      used_bytes: 68665532416,
      free_bytes: 1012435644416,
      percent: 6.4,
      source: 'prometheus/node-exporter',
      measured_at: '2026-11-28T17:21:46Z',
      scope: 'wsl2',
    },
    alerts: [],
  },
  network: { local_ok: true, caddy: { status: 'unknown' }, tunnel: { status: 'unknown' } },
  whatsapp: { status: 'healthy' },
  containers: { available: false, reason: 'socket Docker não exposto' },
}

test('resposta 2xx com contrato real é operacional e mostra CPU/RAM/disco', () => {
  const overview = classifyOverview({ ok: true, status: 200, data: READY, error: null })
  assert.equal(overview.kind, 'ready')
  assert.equal(overviewOperational(overview), true)

  const rows = resourceRows(READY)
  assert.deepEqual(rows.map((row) => row.id), ['cpu', 'memory', 'storage'])
  assert.equal(rows[0].value, '38.1%')
  assert.equal(rows[0].percent, 38.1)
  assert.match(rows[0].origin, /prometheus\/node-exporter/)
  assert.match(rows[0].origin, /3 núcleos/)
  assert.equal(rows[1].value, '23.8%')
  assert.equal(rows[2].value, '6.4%')
  assert.match(rows[2].origin, /\/dev\/sdd/)
})

test('HTTP 404 é endpoint ausente — nunca operacional', () => {
  const overview = classifyOverview({ ok: false, status: 404, data: null, error: 'HTTP 404' })
  assert.equal(overview.kind, 'unavailable')
  assert.equal(overviewOperational(overview), false)
  assert.match(overview.reason, /404/)
})

test('HTTP 500 é erro do servidor — nunca operacional', () => {
  const overview = classifyOverview({ ok: false, status: 500, data: null, error: 'HTTP 500' })
  assert.equal(overview.kind, 'error')
  assert.equal(overviewOperational(overview), false)
})

test('401/403 são falta de autorização, não queda do servidor', () => {
  const unauthorized = classifyOverview({ ok: false, status: 401, data: null, error: 'HTTP 401' })
  const forbidden = classifyOverview({ ok: false, status: 403, data: null, error: 'HTTP 403' })
  assert.equal(unauthorized.kind, 'forbidden')
  assert.equal(forbidden.kind, 'forbidden')
  assert.equal(overviewOperational(unauthorized), false)
  assert.match(unauthorized.reason, /credencial administrativa/)
})

test('falha de conexão é erro e não produz métrica', () => {
  const overview = classifyOverview({
    ok: false,
    status: null,
    data: null,
    error: 'Servidor não encontrado',
  })
  assert.equal(overview.kind, 'error')
  assert.equal(overviewOperational(overview), false)
})

test('métrica ausente mantém null + motivo, nunca zero', () => {
  const partial = {
    ...READY,
    monitoring: {
      ...READY.monitoring,
      memory: { total_bytes: null, used_bytes: null, available_bytes: null, percent: null, reason: 'Fonte de memória indisponível.' },
    },
  }
  const rows = resourceRows(partial)
  const memory = rows.find((row) => row.id === 'memory')
  assert.equal(memory.percent, null)
  assert.equal(memory.value, 'Sem medição')
  assert.equal(memory.reason, 'Fonte de memória indisponível.')
})

test('backup sem execução registrada não inventa data nem sucesso', () => {
  const view = backupsView(READY)
  assert.equal(view.state, 'unknown')
  assert.equal(view.label, 'Nenhum backup registrado')
  assert.match(view.detail, /Sem metadados/)
})

test('backup registrado expõe resultado real', () => {
  const withBackup = {
    ...READY,
    backups: {
      status: 'healthy',
      last_run_at: '2026-11-28T10:00:00Z',
      last_result: 'ok',
      last_success_at: '2026-11-28T10:00:00Z',
      destinations: [],
      history: [],
    },
  }
  const view = backupsView(withBackup)
  assert.equal(view.label, 'Último backup: sucesso')
  assert.match(view.detail, /último sucesso/)
})

test('formatBytes usa unidades reais e não arredonda byte para KB', () => {
  assert.equal(formatBytes(0), '0 B')
  assert.equal(formatBytes(1024), '1.0 KB')
  assert.equal(formatBytes(6214758400), '5.8 GB')
  assert.equal(formatBytes(null), null)
})

test('token administrativo só existe no processo principal', () => {
  const root = path.resolve(__dirname, '..')
  const mainProbe = fs.readFileSync(path.join(root, 'src', 'main', 'probe.ts'), 'utf8')
  const credentials = fs.readFileSync(path.join(root, 'src', 'main', 'credentials.ts'), 'utf8')
  const settings = fs.readFileSync(path.join(root, 'src', 'renderer', 'pages', 'Settings.tsx'), 'utf8')

  assert.match(mainProbe, /GASFLOW_SERVER_ADMIN_TOKEN/)
  assert.match(mainProbe, /readCredential/)
  assert.match(mainProbe, /loginAdmin/)
  assert.match(mainProbe, /refreshAccessToken/)
  assert.match(credentials, /safeStorage/)
  assert.match(credentials, /encryptString/)
  assert.match(credentials, /decryptString/)
  assert.doesNotMatch(credentials, /console\./)
  assert.match(settings, /Credencial administrativa/)
  assert.doesNotMatch(settings, /localStorage/)

  for (const relative of ['src/preload/index.ts', 'src/renderer/lib/bridge.ts']) {
    const source = fs.readFileSync(path.join(root, relative), 'utf8')
    assert.doesNotMatch(
      source,
      /GASFLOW_SERVER_ADMIN_TOKEN|adminToken|Authorization|access_token|refresh_token/i,
      relative,
    )
  }
})
