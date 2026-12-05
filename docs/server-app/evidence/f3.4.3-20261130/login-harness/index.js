// Harness F3.4.3 — exercita o fluxo de login administrativo do app compilado
// contra o backend F3.4.2 com credenciais FICTÍCIAS. Nunca usa credencial real.
const fs = require('node:fs')
const path = require('node:path')
const { app } = require('electron')

const serverApp = path.resolve(__dirname, '../../../../../server-app')

process.on('uncaughtException', (error) => {
  console.log('LOGIN_UNCAUGHT ' + (error && error.stack ? error.stack : String(error)))
  app.exit(1)
})

console.log('LOGIN_HARNESS modulo: ' + serverApp)
const probe = require(path.join(serverApp, 'dist/main/probe.js'))

async function run() {
  const result = {}
  try {
    // Perfil isolado do harness (não é o perfil do app): aponta para o
    // backend local já publicado em F3.4.2.
    const userData = app.getPath('userData')
    fs.mkdirSync(userData, { recursive: true })
    fs.writeFileSync(
      path.join(userData, 'server-config.json'),
      JSON.stringify({ baseUrl: 'http://127.0.0.1:8088' }),
    )
    result.before = probe.adminCredentialStatus()
    const login = await probe.loginAdmin('f343-homologacao-inexistente', 'senha-ficticia-f343')
    result.login = {
      ok: login.ok,
      status: login.status,
      error: login.error,
      credential: login.credential,
    }
  } catch (error) {
    result.error = error instanceof Error ? error.message : String(error)
  }
  console.log('LOGIN_RESULT ' + JSON.stringify(result))
  app.exit(result.error ? 1 : 0)
}

app.whenReady().then(run)

setTimeout(() => {
  console.log('LOGIN_RESULT {"error":"tempo esgotado sem whenReady"}')
  app.exit(3)
}, 20000)
