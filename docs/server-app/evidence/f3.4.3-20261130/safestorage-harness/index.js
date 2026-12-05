// Harness de homologação da F3.4.3 — valida o módulo compilado
// server-app/dist/main/credentials.js com o mesmo Electron 44.11.6 do pacote.
// Usa token sintético (não é credencial real) e nunca imprime o valor do token.
const fs = require('node:fs')
const path = require('node:path')
const { app, safeStorage } = require('electron')

const serverApp = path.resolve(__dirname, '../../../../../server-app')
const credentials = require(path.join(serverApp, 'dist/main/credentials.js'))
const userData = path.join(__dirname, 'userdata')
app.setPath('userData', userData)

function run() {
  const result = {}
  try {
    const access = 'synthetic-access-token-f343-nao-real'
    const refresh = 'synthetic-refresh-token-f343-nao-real'
    result.encryptionAvailable = safeStorage.isEncryptionAvailable()
    result.statusBefore = credentials.credentialStatus()

    credentials.saveCredential({ access_token: access, refresh_token: refresh })
    const loaded = credentials.readCredential()
    result.roundtripAccess = loaded?.access_token === access
    result.roundtripRefresh = loaded?.refresh_token === refresh
    result.statusAfterSave = credentials.credentialStatus()

    const file = path.join(userData, 'admin-credential.bin')
    const bytes = fs.readFileSync(file)
    result.fileBytes = bytes.length
    result.fileHasPlaintextAccess = bytes.includes(Buffer.from(access, 'utf8'))
    result.fileHasPlaintextJsonKey = bytes.includes(Buffer.from('access_token', 'utf8'))

    credentials.clearCredential()
    result.statusAfterClear = credentials.credentialStatus()
    result.fileRemoved = !fs.existsSync(file)
  } catch (error) {
    result.error = error instanceof Error ? error.message : String(error)
    result.stack = error instanceof Error ? error.stack : null
  }
  console.log('SAFESTORAGE_RESULT ' + JSON.stringify(result))
  app.exit(result.error ? 1 : 0)
}

app.whenReady().then(run)
