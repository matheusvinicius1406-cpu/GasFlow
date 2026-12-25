const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const { pathToFileURL } = require('node:url')

const {
  DEFAULT_CONFIG,
  sanitizeStoredConfig,
  parseConfigJson,
  buildConfig,
  serializeConfig,
} = require('../dist/main/config-file.js')
const { isAllowedNavigation } = require('../dist/main/navigation.js')
const {
  STRICT_TLS_OPTIONS,
  DENY_RENDERER_PERMISSION,
  CA_PATH_ENV,
  loadTrustedCa,
  buildStrictTlsOptions,
} = require('../dist/main/security.js')

const projectRoot = path.resolve(__dirname, '..')
const mainSource = fs.readFileSync(path.join(projectRoot, 'src', 'main', 'index.ts'), 'utf8')
const probeSource = fs.readFileSync(path.join(projectRoot, 'src', 'main', 'probe.ts'), 'utf8')
const configSource = fs.readFileSync(path.join(projectRoot, 'src', 'main', 'config.ts'), 'utf8')
const preloadSource = fs.readFileSync(path.join(projectRoot, 'src', 'preload', 'index.ts'), 'utf8')
const bridgeSource = fs.readFileSync(
  path.join(projectRoot, 'src', 'renderer', 'lib', 'bridge.ts'),
  'utf8',
)
const settingsSource = fs.readFileSync(
  path.join(projectRoot, 'src', 'renderer', 'pages', 'Sections.tsx'),
  'utf8',
)

test('config legada com allowSelfSigned:true é ignorada e não altera TLS', () => {
  const migrated = sanitizeStoredConfig({
    baseUrl: 'https://gasflow.exemplo.com/',
    allowSelfSigned: true,
  })
  assert.deepEqual(migrated, { baseUrl: 'https://gasflow.exemplo.com' })
  assert.equal('allowSelfSigned' in migrated, false)
})

test('serialização não reintroduz allowSelfSigned nem outros campos legados', () => {
  const serialized = JSON.parse(
    serializeConfig({ baseUrl: 'https://gasflow.exemplo.com', allowSelfSigned: true }),
  )
  assert.deepEqual(serialized, { baseUrl: 'https://gasflow.exemplo.com' })
})

test('JSON persistido legado é lido sem permitir bypass de TLS', () => {
  const parsed = parseConfigJson(
    JSON.stringify({ baseUrl: 'http://127.0.0.1:8000', allowSelfSigned: true }),
  )
  assert.deepEqual(parsed, { baseUrl: 'http://127.0.0.1:8000' })
})

test('gravação aceita somente baseUrl válida e descarta allowSelfSigned', () => {
  const saved = buildConfig({ baseUrl: 'https://gasflow.exemplo.com', allowSelfSigned: true })
  assert.deepEqual(saved, { baseUrl: 'https://gasflow.exemplo.com' })
  assert.throws(() => buildConfig({ baseUrl: 'http://gasflow.exemplo.com', allowSelfSigned: true }), /HTTPS/)
})

test('JSON inválido cai no padrão sem lançar', () => {
  assert.deepEqual(parseConfigJson('{nao-e-json'), { ...DEFAULT_CONFIG })
})

test('política TLS é estrita e imutável', () => {
  assert.equal(STRICT_TLS_OPTIONS.rejectUnauthorized, true)
  assert.equal(Object.isFrozen(STRICT_TLS_OPTIONS), true)
})

test('nenhum caminho no main desliga a validação de certificados', () => {
  const combined = [mainSource, probeSource, configSource].join('\n')
  assert.doesNotMatch(combined, /rejectUnauthorized\s*:\s*false/)
  assert.doesNotMatch(combined, /allowSelfSigned\s*[:=]/)
  assert.doesNotMatch(combined, /\.allowSelfSigned\b/)
  assert.doesNotMatch(combined, /NODE_TLS_REJECT_UNAUTHORIZED/)
  assert.doesNotMatch(combined, /ignore-certificate-errors/)
  assert.doesNotMatch(combined, /webSecurity\s*:\s*false/)
  assert.match(probeSource, /buildStrictTlsOptions\(/)
  // A política também não pode ser afrouxada no módulo de segurança.
  const securitySource = fs.readFileSync(path.join(projectRoot, 'src', 'main', 'security.ts'), 'utf8')
  assert.doesNotMatch(securitySource, /rejectUnauthorized\s*:\s*false/)
  assert.match(securitySource, /rejectUnauthorized:\s*true/)
})

test('renderer e preload não expõem opção de TLS', () => {
  const combined = [preloadSource, bridgeSource, settingsSource].join('\n')
  assert.doesNotMatch(combined, /allowSelfSigned/)
  assert.doesNotMatch(combined, /rejectUnauthorized/)
})

test('permissões do renderer são negadas por padrão', () => {
  assert.equal(DENY_RENDERER_PERMISSION, false)
  assert.match(mainSource, /setPermissionRequestHandler/)
  assert.match(mainSource, /setPermissionCheckHandler/)
  assert.match(mainSource, /callback\(DENY_RENDERER_PERMISSION\)/)
})

test('produção permite somente o index.html compilado do renderer', () => {
  const rendererFile = path.join(projectRoot, 'dist', 'renderer', 'index.html')
  const policy = { rendererFile }
  const rendererUrl = pathToFileURL(rendererFile).href

  assert.equal(isAllowedNavigation(rendererUrl, policy), true)
  assert.equal(isAllowedNavigation(`${rendererUrl}#/dashboard`, policy), true)
  assert.equal(isAllowedNavigation(pathToFileURL(path.join(projectRoot, 'package.json')).href, policy), false)
  assert.equal(isAllowedNavigation(`${rendererUrl}.evil`, policy), false)
  assert.equal(isAllowedNavigation('file:///etc/passwd', policy), false)
  assert.equal(isAllowedNavigation('file://server/share/index.html', policy), false)
  assert.equal(isAllowedNavigation('https://evil.example/', policy), false)
  assert.equal(isAllowedNavigation('javascript:alert(1)', policy), false)
  assert.equal(isAllowedNavigation('nao-e-url', policy), false)
})

test('desenvolvimento permite somente a origem explícita do Vite', () => {
  const rendererFile = path.join(projectRoot, 'dist', 'renderer', 'index.html')
  const policy = { rendererFile, devServerUrl: 'http://localhost:5174' }

  assert.equal(isAllowedNavigation('http://localhost:5174/', policy), true)
  assert.equal(isAllowedNavigation('http://localhost:5174/dashboard?x=1', policy), true)
  assert.equal(isAllowedNavigation('http://localhost:5174.evil.example/', policy), false)
  assert.equal(isAllowedNavigation('https://localhost:5174/', policy), false)
  assert.equal(isAllowedNavigation('http://127.0.0.1:5174/', policy), false)
})

test('sem URL de desenvolvimento, nenhuma origem HTTP é aceita', () => {
  const rendererFile = path.join(projectRoot, 'dist', 'renderer', 'index.html')
  const policy = { rendererFile }
  assert.equal(isAllowedNavigation('http://localhost:5174/', policy), false)
})

test('endereço padrão é o hostname coberto pela CA interna (gasflow.home)', () => {
  assert.equal(DEFAULT_CONFIG.baseUrl, 'https://gasflow.home')
  assert.equal('allowSelfSigned' in DEFAULT_CONFIG, false)
})

test('CA interna é opcional, aditiva e não substitui as raízes do sistema', () => {
  const none = loadTrustedCa({})
  assert.equal(none.source, 'none')
  assert.equal(none.pem, null)
  assert.equal(none.error, null)

  const missing = loadTrustedCa({ [CA_PATH_ENV]: path.join(os.tmpdir(), 'nao-existe-ca-x.pem') })
  assert.equal(missing.pem, null)
  assert.match(missing.error, /não pôde ser lido/)

  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'gasflow-ca-'))
  const invalid = path.join(dir, 'invalida.pem')
  fs.writeFileSync(invalid, 'nao-e-certificado', 'utf8')
  const loadedInvalid = loadTrustedCa({ [CA_PATH_ENV]: invalid })
  assert.equal(loadedInvalid.pem, null)
  assert.match(loadedInvalid.error, /PEM válido/)

  const valid = path.join(dir, 'ca.pem')
  const pem = '-----BEGIN CERTIFICATE-----\nTESTE\n-----END CERTIFICATE-----\n'
  fs.writeFileSync(valid, pem, 'utf8')
  const loaded = loadTrustedCa({ [CA_PATH_ENV]: valid })
  assert.equal(loaded.source, 'environment')
  assert.equal(loaded.error, null)
  assert.equal(loaded.pem.includes('BEGIN CERTIFICATE'), true)

  const strict = buildStrictTlsOptions(null)
  assert.equal(strict.rejectUnauthorized, true)
  assert.equal('ca' in strict, false)
  const aditive = buildStrictTlsOptions(pem)
  assert.equal(aditive.rejectUnauthorized, true)
  assert.equal(Array.isArray(aditive.ca), true)
  assert.equal(aditive.ca.includes(pem), true)
  assert.equal(aditive.ca.length > 1, true)
  fs.rmSync(dir, { recursive: true, force: true })
})

test('IPC é allowlist fixa, auditada e sem canal genérico', () => {
  const ipcSource = fs.readFileSync(path.join(projectRoot, 'src', 'main', 'ipc.ts'), 'utf8')
  const preload = preloadSource
  const declared = [...ipcSource.matchAll(/'server:[a-z:]+'/g)].map((m) => m[0])
  const unique = [...new Set(declared)]
  assert.deepEqual(unique, [
    "'server:status'",
    "'server:overview'",
    "'server:diagnostics'",
    "'server:config:get'",
    "'server:config:set'",
    "'server:auth:status'",
    "'server:auth:login'",
    "'server:auth:logout'",
    "'server:audit:list'",
  ])
  const handled = [...ipcSource.matchAll(/ipcMain\.handle\('([^']+)'/g)].map((m) => m[1])
  for (const channel of handled) assert.equal(unique.includes(`'${channel}'`), true)
  assert.equal(handled.length, unique.length)
  // O preload só invoca canais literais presentes na allowlist.
  const invoked = [...preload.matchAll(/ipcRenderer\.invoke\('([^']+)'/g)].map((m) => m[1])
  for (const channel of invoked) assert.equal(unique.includes(`'${channel}'`), true)
  assert.doesNotMatch(preload, /ipcRenderer\.(send|sendSync|invoke)\([^')]/)
  assert.match(ipcSource, /LocalAuditLog/)
  assert.match(ipcSource, /MutationGuard/)
  assert.match(ipcSource, /withTimeout/)
  assert.doesNotMatch(ipcSource, /rejectUnauthorized/)
  // Nenhum terminal/shell/Docker socket exposto ao renderer.
  assert.doesNotMatch(ipcSource, /child_process|execFile|spawn|docker\.sock/i)
  assert.doesNotMatch(preload, /child_process|execFile|spawn|docker\.sock/i)
})

test('endpoints públicos /health e /ready não enviam credencial administrativa', () => {
  assert.doesNotMatch(postLoginRegion(probeSource), /authHeader\(\)/)
  // A credencial só é anexada na rota administrativa de overview.
  const overviewStart = probeSource.indexOf('export async function probeOverview')
  assert.notEqual(overviewStart, -1)
  assert.match(probeSource.slice(overviewStart, overviewStart + 800), /authHeader\(\)/)
})

function postLoginRegion(source) {
  const login = source.indexOf('export async function loginAdmin')
  const overview = source.indexOf('export async function probeOverview')
  return source.slice(login, overview)
}
