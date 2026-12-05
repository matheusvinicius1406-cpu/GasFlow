const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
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
const { STRICT_TLS_OPTIONS, DENY_RENDERER_PERMISSION } = require('../dist/main/security.js')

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
  assert.match(probeSource, /\.\.\.STRICT_TLS_OPTIONS/)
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
