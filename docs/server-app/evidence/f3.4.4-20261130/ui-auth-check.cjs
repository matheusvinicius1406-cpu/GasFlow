/**
 * Harness de homologação F3.4.4 — autenticação no aplicativo EMPACOTADO.
 *
 * Abre o executável de `release/win-unpacked` com o mesmo perfil do usuário,
 * conecta no DevTools Protocol e dirige a UI real (formulário de Configurações,
 * navegação, botão Atualizar e "Remover credencial"). Nada é simulado: os
 * inputs são preenchidos no DOM do renderer e o login passa por
 * preload → IPC → processo principal → backend.
 *
 * A senha chega por variável de ambiente e nunca é impressa. O script imprime
 * apenas um resumo JSON sanitizado (status, booleanos, textos de UI e
 * caminhos das capturas).
 *
 * Uso:
 *   GASFLOW_EVIDENCE_ADMIN_PASSWORD=... node ui-auth-check.cjs <login|session>
 */
const { spawn } = require('node:child_process')
const fs = require('node:fs')
const path = require('node:path')

const PORT = Number(process.env.GASFLOW_EVIDENCE_CDP_PORT || 9333)
const APP = process.env.GASFLOW_EVIDENCE_APP
const EVIDENCE = process.env.GASFLOW_EVIDENCE_DIR
const STEP = process.argv[2] || 'login'
/** Prefixo opcional para distinguir capturas (ex.: "instalado-"). */
const TAG = process.env.GASFLOW_EVIDENCE_TAG || ''
const USER = process.env.GASFLOW_EVIDENCE_ADMIN_USER || 'admin'
const PASSWORD = process.env.GASFLOW_EVIDENCE_ADMIN_PASSWORD || ''

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

function log(label, value) {
  console.log(`[${label}]`, typeof value === 'string' ? value : JSON.stringify(value))
}

async function waitForTarget(timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`http://127.0.0.1:${PORT}/json/list`)
      const targets = await response.json()
      const page = targets.find((t) => t.type === 'page' && t.webSocketDebuggerUrl)
      if (page) return page
    } catch {
      // ainda subindo
    }
    await sleep(300)
  }
  throw new Error('renderer não apareceu no CDP')
}

class Cdp {
  constructor(ws) {
    this.ws = ws
    this.id = 0
    this.pending = new Map()
    ws.addEventListener('message', (event) => {
      const message = JSON.parse(event.data)
      if (message.id && this.pending.has(message.id)) {
        const { resolve, reject } = this.pending.get(message.id)
        this.pending.delete(message.id)
        if (message.error) reject(new Error(message.error.message))
        else resolve(message.result)
      }
    })
  }

  send(method, params = {}) {
    const id = ++this.id
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject })
      this.ws.send(JSON.stringify({ id, method, params }))
    })
  }

  async evaluate(expression, awaitPromise = true) {
    const result = await this.send('Runtime.evaluate', {
      expression,
      awaitPromise,
      returnByValue: true,
      userGesture: true,
    })
    if (result.exceptionDetails) {
      const text =
        result.exceptionDetails.exception?.description || result.exceptionDetails.text
      throw new Error(`evaluate falhou: ${text}`)
    }
    return result.result?.value
  }

  async screenshot(file) {
    const shot = await this.send('Page.captureScreenshot', { format: 'png' })
    fs.writeFileSync(file, Buffer.from(shot.data, 'base64'))
  }
}

async function connect() {
  const target = await waitForTarget()
  const ws = new WebSocket(target.webSocketDebuggerUrl)
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve, { once: true })
    ws.addEventListener('error', reject, { once: true })
  })
  const cdp = new Cdp(ws)
  await cdp.send('Runtime.enable')
  await cdp.send('Page.enable')
  return { cdp, close: () => ws.close() }
}

const PLAYWRIGHT_STYLE_SET = `
function setValue(selector, value) {
  const el = document.querySelector(selector);
  if (!el) return false;
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
  setter.call(el, value);
  el.dispatchEvent(new Event('input', { bubbles: true }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
  return true;
}
`

async function openSettings(cdp) {
  const clicked = await cdp.evaluate(`(() => {
    const item = [...document.querySelectorAll('.nav-item')]
      .find((node) => (node.textContent || '').trim() === 'Configurações');
    if (!item) return false;
    item.click();
    return true;
  })()`)
  await sleep(800)
  return clicked
}

async function openDashboard(cdp) {
  const clicked = await cdp.evaluate(`(() => {
    const item = [...document.querySelectorAll('.nav-item')]
      .find((node) => (node.textContent || '').trim() === 'Dashboard');
    if (!item) return false;
    item.click();
    return true;
  })()`)
  await sleep(500)
  return clicked
}

async function authStatus(cdp) {
  return cdp.evaluate(`window.gasflowServer.getAuthStatus()`)
}

async function overviewProbe(cdp) {
  return cdp.evaluate(
    `(async () => {
      const r = await window.gasflowServer.getOverview();
      const data = r && r.data ? r.data : null;
      return {
        ok: !!(r && r.ok),
        status: r ? r.status : null,
        error: r ? r.error : null,
        has_data: !!data,
        generated_at: data && data.generated_at ? data.generated_at : null,
        backend_status: data && data.backend ? data.backend.status : null,
        database_status: data && data.database ? data.database.status : null,
        services: data && Array.isArray(data.services) ? data.services.length : null,
        keys: data ? Object.keys(data).sort() : [],
      };
    })()`,
  )
}

async function uiSnapshot(cdp) {
  return cdp.evaluate(`(() => {
    const text = document.body.innerText;
    return {
      url: location.href,
      title: document.title,
      has_login_form: !!document.querySelector('#adminUser') && !!document.querySelector('#adminPassword'),
      auth_badges: [...document.querySelectorAll('.badge')].map((n) => n.textContent.trim()),
      banners: [...document.querySelectorAll('.banner, [class*="banner"]')].map((n) => n.innerText.trim()).slice(0, 12),
      buttons: [...document.querySelectorAll('button')].map((n) => n.textContent.trim()).filter(Boolean),
      text_sample: text.slice(0, 1600),
    };
  })()`)
}

async function rendererSecurity(cdp) {
  return cdp.evaluate(`(() => {
    const api = window.gasflowServer || {};
    const keys = Object.keys(api);
    const storage = JSON.stringify(localStorage);
    return {
      bridge_keys: keys,
      bridge_has_tokenish_key: keys.some((k) => /token|senha|password|credential/i.test(k)),
      local_storage: storage,
      node_available: typeof window.require !== 'undefined' || typeof window.process !== 'undefined',
    };
  })()`)
}

async function loginThroughUi(cdp) {
  const settings = await openSettings(cdp)
  const formReady = await cdp.evaluate(
    `!!document.querySelector('#adminUser') && !!document.querySelector('#adminPassword')`,
  )
  if (!settings || !formReady) throw new Error('tela de Configurações não abriu')

  const filled = await cdp.evaluate(`(() => {
    ${PLAYWRIGHT_STYLE_SET}
    const a = setValue('#adminUser', ${JSON.stringify(USER)});
    const b = setValue('#adminPassword', ${JSON.stringify(PASSWORD)});
    return a && b;
  })()`)
  if (!filled) throw new Error('não foi possível preencher o formulário')

  await sleep(300)
  const submitted = await cdp.evaluate(`(() => {
    const button = [...document.querySelectorAll('button')]
      .find((node) => (node.textContent || '').trim() === 'Conectar');
    if (!button) return false;
    button.click();
    return true;
  })()`)
  if (!submitted) throw new Error('botão Conectar não encontrado')

  const deadline = Date.now() + 25000
  while (Date.now() < deadline) {
    const state = await cdp.evaluate(`(() => {
      const buttons = [...document.querySelectorAll('button')].map((n) => n.textContent.trim());
      const text = document.body.innerText;
      return {
        connecting: buttons.includes('Conectando…'),
        success: text.includes('Credencial administrativa protegida pelo sistema operacional.'),
        failure: text.includes('Falha na credencial'),
        text,
      };
    })()`)
    if (state.success) return { ok: true, failure: null }
    if (!state.connecting && state.failure) {
      const detail = state.text.split('\\n').find((line) => /Usuário ou senha|HTTP|Falha/.test(line))
      return { ok: false, failure: detail || 'falha não detalhada' }
    }
    await sleep(400)
  }
  throw new Error('login não concluiu dentro do tempo')
}

async function logoutThroughUi(cdp) {
  await openSettings(cdp)
  const clicked = await cdp.evaluate(`(() => {
    const button = [...document.querySelectorAll('button')]
      .find((node) => (node.textContent || '').trim() === 'Remover credencial');
    if (!button) return false;
    button.click();
    return true;
  })()`)
  if (!clicked) throw new Error('botão Remover credencial não encontrado')

  const deadline = Date.now() + 15000
  while (Date.now() < deadline) {
    const done = await cdp.evaluate(
      `document.body.innerText.includes('Credencial removida do cofre do sistema operacional.')`,
    )
    if (done) return true
    await sleep(300)
  }
  return false
}

async function credentialFileInfo() {
  const file = path.join(process.env.APPDATA || '', 'gasflow-server', 'admin-credential.bin')
  try {
    const buffer = fs.readFileSync(file)
    return {
      exists: true,
      bytes: buffer.length,
      contains_plaintext_marker:
        buffer.includes(Buffer.from('access_token')) ||
        buffer.includes(Buffer.from('refresh_token')),
    }
  } catch {
    return { exists: false, bytes: 0, contains_plaintext_marker: false }
  }
}

function killApp() {
  return new Promise((resolve) => {
    const killer = spawn('taskkill', ['/IM', 'GasFlow Server.exe', '/F'], { stdio: 'ignore' })
    killer.on('exit', () => setTimeout(resolve, 1200))
    killer.on('error', () => resolve())
  })
}

async function launchApp() {
  if (!APP || !fs.existsSync(APP)) throw new Error('executável empacotado não encontrado')
  const child = spawn(APP, [`--remote-debugging-port=${PORT}`], {
    env: { ...process.env },
    stdio: 'ignore',
    detached: false,
  })
  child.on('error', (error) => console.error('[app] falha ao iniciar:', error.message))
  return child
}

async function main() {
  if (STEP === 'login' && !PASSWORD) throw new Error('senha de evidência ausente no ambiente')
  if (!EVIDENCE) throw new Error('diretório de evidências ausente no ambiente')
  fs.mkdirSync(EVIDENCE, { recursive: true })

  await killApp()
  const child = await launchApp()
  const { cdp, close } = await connect()
  const summary = { step: STEP }

  try {
    await sleep(2500)
    summary.renderer = await rendererSecurity(cdp)

    if (STEP === 'login') {
      summary.before = await authStatus(cdp)
      summary.overview_before = await overviewProbe(cdp)
      summary.login = await loginThroughUi(cdp)
      summary.after = await authStatus(cdp)
      summary.password_field_cleared = await cdp.evaluate(
        `document.querySelector('#adminPassword') ? document.querySelector('#adminPassword').value === '' : null`,
      )
      summary.ui_after_login = await uiSnapshot(cdp)
      await cdp.screenshot(path.join(EVIDENCE, `${TAG}f3.4.4-ui-login-ok-1280x820.png`))

      await openDashboard(cdp)
      // Atualização explícita: o Dashboard só reconsulta a cada 30 s.
      await cdp.evaluate(`(() => {
        const button = document.querySelector('button[aria-label="Atualizar"]');
        if (button) { button.click(); return true; }
        return false;
      })()`)
      await sleep(3500)
      summary.overview_after = await overviewProbe(cdp)
      summary.dashboard = await cdp.evaluate(`(() => {
        const text = document.body.innerText;
        return {
          connected: text.includes('Conectado'),
          operational: text.includes('Operacional'),
          unauthorized: /Acesso não autorizado|HTTP 401/i.test(text),
          text_sample: text.slice(0, 2200),
        };
      })()`)
      await cdp.screenshot(path.join(EVIDENCE, `${TAG}f3.4.4-ui-dashboard-autenticado-1280x820.png`))
      summary.credential_file = await credentialFileInfo()
    }

    if (STEP === 'logged-out') {
      await sleep(1500)
      summary.auth_logged_out = await authStatus(cdp)
      await cdp.evaluate(`(() => {
        const button = document.querySelector('button[aria-label="Atualizar"]');
        if (button) { button.click(); return true; }
        return false;
      })()`)
      await sleep(3500)
      summary.scrolled = await cdp.evaluate(`(() => {
        const el = document.querySelector('.content');
        if (!el) return 0;
        el.scrollTop = 980;
        return el.scrollTop;
      })()`)
      await sleep(800)
      summary.overview_logged_out = await overviewProbe(cdp)
      summary.dashboard_logged_out = await cdp.evaluate(`(() => {
        const text = document.body.innerText;
        return {
          unauthorized: /Acesso não autorizado|HTTP 401|sem autorização/i.test(text),
          text_sample: text.slice(0, 1600),
        };
      })()`)
      await cdp.screenshot(path.join(EVIDENCE, `${TAG}f3.4.4-ui-sem-credencial-1280x820.png`))
    }

    if (STEP === 'session') {
      summary.persisted_auth = await authStatus(cdp)
      summary.persisted_overview = await overviewProbe(cdp)
      await openDashboard(cdp)
      await sleep(1200)
      summary.dashboard_persisted = await cdp.evaluate(`(() => {
        const text = document.body.innerText;
        return {
          connected: text.includes('Conectado'),
          operational: text.includes('Operacional'),
          unauthorized: /Acesso não autorizado|HTTP 401/i.test(text),
          text_sample: text.slice(0, 2200),
        };
      })()`)
      await cdp.screenshot(path.join(EVIDENCE, `${TAG}f3.4.4-ui-persistencia-1280x820.png`))

      summary.logout_ui = await logoutThroughUi(cdp)
      summary.after_logout = await authStatus(cdp)
      summary.after_logout_file = await credentialFileInfo()
      summary.overview_after_logout = await overviewProbe(cdp)
      await openDashboard(cdp)
      await cdp.evaluate(`(() => {
        const button = document.querySelector('button[aria-label="Atualizar"]');
        if (button) { button.click(); return true; }
        return false;
      })()`)
      await sleep(3500)
      summary.dashboard_after_logout = await cdp.evaluate(`(() => {
        const text = document.body.innerText;
        return {
          unauthorized: /Acesso não autorizado|HTTP 401/i.test(text),
          connected: text.includes('Conectado'),
          text_sample: text.slice(0, 1800),
        };
      })()`)
      await cdp.evaluate(`(() => {
        const el = document.querySelector('.content');
        if (!el) return 0;
        el.scrollTop = 980;
        return el.scrollTop;
      })()`)
      await sleep(800)
      await cdp.screenshot(path.join(EVIDENCE, `${TAG}f3.4.4-ui-after-logout-1280x820.png`))
    }

    log('resumo', summary)
    fs.writeFileSync(
      path.join(EVIDENCE, `f3.4.4-${TAG}${STEP}-summary.json`),
      JSON.stringify(summary, null, 2),
    )
  } finally {
    try {
      close()
    } catch {}
    await killApp()
    if (!child.killed) child.kill()
  }
}

main().catch((error) => {
  console.error('[erro]', error instanceof Error ? error.message : String(error))
  process.exitCode = 1
})
