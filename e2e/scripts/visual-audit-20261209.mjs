// `@playwright/test` é a dependência declarada do pacote e2e; `playwright` chega
// só como dependência transitiva, então importar dele quebraria num install
// limpo. Ambos reexportam `chromium` e `request`.
import { chromium, request } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'

const BASE = process.env.BASE_URL || 'http://localhost:8080'
// Certificado interno do Home Server (CA própria) e resolução do nome interno,
// sem mexer no hosts da máquina: o Chromium resolve e aceita o certificado.
const IGNORE_TLS = process.env.IGNORE_HTTPS_ERRORS === '1'
const HOST_RULES = process.env.HOST_RESOLVER_RULES || ''
const OUT = process.env.OUT_DIR || path.resolve('..', 'docs', 'reports', 'evidencias-homologacao', 'visual-20261209')
mkdirSync(OUT, { recursive: true })

const routes = [
  ['login', '/login', false],
  ['dashboard', '/', true],
  ['orders', '/orders', true],
  ['order-new', '/orders/new', true],
  ['customers', '/customers', true],
  ['customer-new', '/customers/new', true],
  ['products', '/products', true],
  ['product-new', '/products/new', true],
  ['inventory', '/inventory', true],
  ['deliveries', '/deliveries', true],
  ['drivers', '/drivers', true],
  ['whatsapp', '/whatsapp', true],
  ['whatsapp-contacts', '/whatsapp/contacts', true],
  ['finance', '/finance', true],
  ['settings', '/settings', true],
  ['settings-ai', '/settings/ai', true],
]

// O context de API resolve DNS pelo Node (não usa as regras do Chromium), então
// aceita um endereço alternativo — ex.: https://127.0.0.1:8443 — mantendo o
// Host/SNI do servidor.
const API_BASE = process.env.API_BASE_URL || BASE
const apiHost = process.env.API_HOST || ''
const api = await request.newContext({
  baseURL: API_BASE,
  ignoreHTTPSErrors: IGNORE_TLS,
  ...(apiHost ? { extraHTTPHeaders: { Host: apiHost } } : {}),
})
const login = await api.post('/api/auth/login', { data: { username: 'admin', password: process.env.ADMIN_PASSWORD || 'admin123' } })
if (login.status() !== 200) {
  console.error('login failed', login.status(), (await login.text()).slice(0, 200))
  process.exit(1)
}
const body = await login.json()
await api.dispose()
const token = body.access_token
if (!token) {
  console.error('login sem access_token', JSON.stringify(body).slice(0, 200))
  process.exit(1)
}

const browser = await chromium.launch(
  HOST_RULES ? { args: [`--host-resolver-rules=${HOST_RULES}`] } : {}
)
const context = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  deviceScaleFactor: 1,
  ignoreHTTPSErrors: IGNORE_TLS,
})
await context.addInitScript((token) => {
  window.localStorage.setItem('gasflow_token', token)
}, token)

const report = []
for (const [name, route, auth] of routes) {
  const page = await context.newPage()
  const consoleErrors = []
  const failed = []
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text().slice(0, 300)) })
  page.on('requestfailed', (r) => failed.push(`${r.method()} ${r.url()} ${r.failure()?.errorText || ''}`))
  if (!auth) await page.addInitScript(() => window.localStorage.removeItem('gasflow_token'))
  let status = null
  try {
    const resp = await page.goto(BASE + route, { waitUntil: 'networkidle', timeout: 45000 })
    status = resp?.status() ?? null
  } catch (e) {
    consoleErrors.push('NAV: ' + e.message)
  }
  // Este host leva 0,5-3 s por endpoint de dashboard: um print fixo em 1,2 s
  // pegava o skeleton de carregamento e parecia defeito de UI.
  await page.waitForTimeout(Number(process.env.SETTLE_MS || 3000))
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true })
  report.push({ name, route, httpStatus: status, url: page.url(), consoleErrors, failedRequests: failed })
  await page.close()
}

await browser.close()
writeFileSync(path.join(OUT, 'visual-report.json'), JSON.stringify(report, null, 2))
console.log(JSON.stringify(report.map((r) => ({ name: r.name, status: r.httpStatus, errors: r.consoleErrors.length, failed: r.failedRequests.length })), null, 2))
