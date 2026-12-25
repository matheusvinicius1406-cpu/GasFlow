import fs from 'node:fs'
import path from 'node:path'
import { app, BrowserWindow, session, shell } from 'electron'
import { LocalAuditLog } from './audit-log'
import { registerIpcHandlers } from './ipc'
import { isAllowedNavigation } from './navigation'
import { DENY_RENDERER_PERMISSION } from './security'

/**
 * Só usa servidor de desenvolvimento quando a URL é passada explicitamente.
 * Caso contrário abre a UI compilada em dist/renderer — assim `npm start`
 * funciona sem depender do Vite.
 */
const DEV_SERVER_URL = process.env.GASFLOW_SERVER_DEV_URL

/**
 * Modo de fumaça (homologação): abre a janela real, exercita a ponte IPC,
 * captura a tela e encerra. Só é ativado com GASFLOW_SERVER_SMOKE=1.
 */
const SMOKE = process.env.GASFLOW_SERVER_SMOKE === '1'

/**
 * Homologação: resolução e página opcionais. Sem estas variáveis o smoke
 * continua idêntico ao anterior (1280×820, dashboard).
 * Ex.: GASFLOW_SERVER_SMOKE_SIZE=1440x900 GASFLOW_SERVER_SMOKE_PAGE=Infraestrutura
 */
function smokeSize(): { width: number; height: number } | null {
  const raw = process.env.GASFLOW_SERVER_SMOKE_SIZE
  if (!raw) return null
  const match = /^(\d{3,4})x(\d{3,4})$/.exec(raw.trim())
  if (!match) return null
  return { width: Number(match[1]), height: Number(match[2]) }
}

const SMOKE_PAGE = process.env.GASFLOW_SERVER_SMOKE_PAGE ?? null
const SMOKE_OUT = process.env.GASFLOW_SERVER_SMOKE_OUT ?? null
/** Mantém a janela oculta na captura: evita interação durante a espera. */
const SMOKE_HIDDEN = process.env.GASFLOW_SERVER_SMOKE_HIDDEN === '1'

/**
 * Viewport emulado para a captura. Necessário quando a tela física é menor
 * que a resolução inspecionada: o Chromium passa a layoutar em 1440×900 e o
 * capturePage devolve a imagem nesse tamanho.
 */
function smokeEmulate(): { width: number; height: number } | null {
  const raw = process.env.GASFLOW_SERVER_SMOKE_EMULATE
  if (!raw) return null
  const match = /^(\d{3,4})x(\d{3,4})$/.exec(raw.trim())
  if (!match) return null
  return { width: Number(match[1]), height: Number(match[2]) }
}

/** Rola a área de conteúdo antes da captura, para inspecionar o restante da página. */
function smokeScroll(): number {
  const raw = Number(process.env.GASFLOW_SERVER_SMOKE_SCROLL)
  return Number.isFinite(raw) && raw > 0 ? raw : 0
}

/** Espera antes da captura (ms). Permite observar mais de um ciclo de 30 s. */
function smokeDelay(): number {
  const raw = Number(process.env.GASFLOW_SERVER_SMOKE_DELAY)
  if (!Number.isFinite(raw) || raw < 0) return 2500
  return Math.min(raw, 120_000)
}

const SMOKE_SCRIPT = [
  '(async () => {',
  '  const before = await window.gasflowServer.getConfig();',
  '  const saved = await window.gasflowServer.setConfig(before);',
  '  const auth = await window.gasflowServer.getAuthStatus();',
  '  const status = await window.gasflowServer.getStatus();',
  '  const overview = await window.gasflowServer.getOverview();',
  '  return JSON.stringify({',
  '    before, after: saved.config,',
  '    auth: { available: auth.available, configured: auth.configured, source: auth.source },',
  '    status: { ok: status.ok, code: status.status, error: status.error, data: status.data },',
  '    overview: { ok: overview.ok, code: overview.status, error: overview.error },',
  '  });',
  '})()',
].join('\n')

let mainWindow: BrowserWindow | null = null

function createWindow(): void {
  const rendererFile = path.join(__dirname, '../renderer/index.html')
  const navigationPolicy = { devServerUrl: DEV_SERVER_URL, rendererFile }

  const size = smokeSize()

  mainWindow = new BrowserWindow({
    width: size?.width ?? 1280,
    height: size?.height ?? 820,
    minWidth: 1024,
    minHeight: 680,
    backgroundColor: '#0b0b0d',
    title: 'GasFlow Server',
    show: false,
    webPreferences: {
      preload: path.join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webSecurity: true,
      allowRunningInsecureContent: false,
    },
  })

  mainWindow.once('ready-to-show', () => {
    if (!SMOKE_HIDDEN) mainWindow?.show()
    if (SMOKE) {
      console.log('[smoke] janela pronta e visivel:', JSON.stringify(mainWindow?.getBounds()))
    }
  })

  mainWindow.webContents.on('did-finish-load', () => {
    if (!SMOKE) return
    console.log('[smoke] renderer carregado')
    if (!SMOKE_HIDDEN) mainWindow?.show()
    setTimeout(async () => {
      try {
        const bridge = await mainWindow!.webContents.executeJavaScript(SMOKE_SCRIPT)
        console.log('[smoke] bridge:', bridge)
      } catch (error) {
        console.error('[smoke] falha na ponte IPC:', error)
      }
      if (SMOKE_PAGE) {
        try {
          const clicked = await mainWindow!.webContents.executeJavaScript(
            `(() => {
              const target = ${JSON.stringify(SMOKE_PAGE)};
              const item = [...document.querySelectorAll('.nav-item')]
                .find((node) => (node.textContent || '').trim() === target);
              if (!item) return false;
              item.click();
              return true;
            })()`,
          )
          console.log('[smoke] pagina:', SMOKE_PAGE, 'clicada:', clicked)
          await new Promise((resolve) => setTimeout(resolve, 700))
        } catch (error) {
          console.error('[smoke] falha ao navegar:', error)
        }
      }
      try {
        const activePage = await mainWindow!.webContents.executeJavaScript(
          `document.querySelector('.nav-item[aria-current="page"]')?.textContent?.trim() ?? null`,
        )
        console.log('[smoke] pagina ativa:', activePage)
      } catch (error) {
        console.error('[smoke] falha ao ler a pagina ativa:', error)
      }

      const emulate = SMOKE ? smokeEmulate() : null
      if (emulate) {
        try {
          mainWindow!.webContents.debugger.attach('1.3')
          await mainWindow!.webContents.debugger.sendCommand('Emulation.setDeviceMetricsOverride', {
            width: emulate.width,
            height: emulate.height,
            deviceScaleFactor: 1,
            mobile: false,
          })
          await new Promise((resolve) => setTimeout(resolve, 600))
          console.log('[smoke] viewport emulado:', emulate.width + 'x' + emulate.height)
        } catch (error) {
          console.error('[smoke] falha ao emular viewport:', error)
        }
      }
      const scroll = SMOKE ? smokeScroll() : 0
      if (scroll > 0) {
        try {
          const applied = await mainWindow!.webContents.executeJavaScript(
            `(() => { const el = document.querySelector('.content'); if (!el) return 0; el.scrollTop = ${scroll}; return el.scrollTop; })()`,
          )
          await new Promise((resolve) => setTimeout(resolve, 1200))
          console.log('[smoke] scroll:', scroll, 'aplicado:', applied)
        } catch (error) {
          console.error('[smoke] falha ao rolar:', error)
        }
      }

      try {
        const image = await mainWindow!.webContents.capturePage()
        const size = image.getSize()
        const out = SMOKE_OUT
          ? path.resolve(SMOKE_OUT)
          : path.join(app.getAppPath(), 'dist', 'smoke-window.png')
        fs.writeFileSync(out, image.toPNG())
        console.log('[smoke] visivel:', mainWindow!.isVisible(), 'bounds:', JSON.stringify(mainWindow!.getBounds()))
        console.log('[smoke] captura:', size.width + 'x' + size.height, '->', out)
      } catch (error) {
        console.error('[smoke] falha na captura:', error)
      }
      console.log('[smoke] encerrando com sucesso')
      app.exit(0)
    }, smokeDelay())
  })

  mainWindow.webContents.on('did-fail-load', (_event, code, description) => {
    console.error('[smoke] falha ao carregar renderer:', code, description)
    if (SMOKE) app.exit(1)
  })

  // Nada de abrir janelas arbitrárias; links externos vão para o navegador.
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) void shell.openExternal(url)
    return { action: 'deny' }
  })

  // Produção: somente o index.html compilado. Desenvolvimento: somente a
  // origem do Vite definida explicitamente. Qualquer outro destino é bloqueado.
  mainWindow.webContents.on('will-navigate', (event, url) => {
    if (!isAllowedNavigation(url, navigationPolicy)) event.preventDefault()
  })

  // Redirecionamentos também não podem ampliar a allowlist.
  mainWindow.webContents.on('will-redirect', (event, url) => {
    if (!isAllowedNavigation(url, navigationPolicy)) event.preventDefault()
  })

  if (DEV_SERVER_URL) {
    void mainWindow.loadURL(DEV_SERVER_URL)
  } else {
    void mainWindow.loadFile(rendererFile)
  }

  mainWindow.on('closed', () => {
    mainWindow = null
  })
}

app.whenReady().then(() => {
  // Trilha de auditoria local (append-only). Sem tokens, senhas ou headers.
  try {
    const auditLog = new LocalAuditLog(path.join(app.getPath('userData'), 'audit-log.jsonl'))
    auditLog.append({
      action: 'app.ready',
      outcome: 'ok',
      actor: 'local-operator',
      detail: `GasFlow Server ${app.getVersion()}`,
    })
  } catch {
    // Auditoria nunca impede a abertura do aplicativo.
  }

  // Nenhuma permissão de câmera, microfone, geolocalização ou notificação:
  // o renderer é somente leitura e não precisa de acesso ao dispositivo.
  session.defaultSession.setPermissionRequestHandler((_webContents, _permission, callback) => {
    callback(DENY_RENDERER_PERMISSION)
  })
  session.defaultSession.setPermissionCheckHandler(() => DENY_RENDERER_PERMISSION)

  registerIpcHandlers()
  createWindow()

  if (SMOKE) {
    // Rede de segurança: nunca deixa o smoke pendurado.
    setTimeout(() => {
      console.error('[smoke] tempo esgotado sem carregar o renderer')
      app.exit(2)
    }, 20_000 + smokeDelay())
  }

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow()
  })
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})
