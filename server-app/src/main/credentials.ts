import fs from 'node:fs'
import path from 'node:path'
import { app, safeStorage } from 'electron'

/**
 * Credencial administrativa do Home Server.
 *
 * O segredo (access + refresh token) é cifrado pelo `safeStorage` do Electron,
 * que delega a proteção ao cofre do sistema operacional (DPAPI no Windows,
 * Keychain no macOS, libsecret/qualidade do keyring no Linux). O arquivo
 * resultante só pode ser decifrado pelo mesmo usuário do SO.
 *
 * Regras de segurança:
 * - nenhum token é devolvido ao renderer;
 * - nenhum token é gravado em `server-config.json` ou em localStorage;
 * - se o armazenamento seguro não estiver disponível, nada é persistido
 *   (jamais caímos para texto puro);
 * - nada aqui escreve credenciais em log.
 */
export interface StoredCredential {
  access_token: string
  refresh_token: string | null
}

export interface CredentialStatus {
  /** `safeStorage` disponível neste sistema. */
  available: boolean
  /** Existe credencial persistida (cifrada). */
  configured: boolean
  /** De onde a credencial efetiva vem: ambiente (homologação) ou cofre. */
  source: 'environment' | 'safeStorage' | 'none'
}

const MAX_TOKEN_LENGTH = 8192
const FILE_NAME = 'admin-credential.bin'

function credentialPath(): string {
  return path.join(app.getPath('userData'), FILE_NAME)
}

function isToken(value: unknown): value is string {
  return (
    typeof value === 'string' &&
    value.length > 0 &&
    value.length <= MAX_TOKEN_LENGTH &&
    !/[\r\n]/.test(value)
  )
}

function parseStored(raw: string): StoredCredential | null {
  try {
    const parsed: unknown = JSON.parse(raw)
    if (typeof parsed !== 'object' || parsed === null) return null
    const candidate = parsed as Record<string, unknown>
    if (!isToken(candidate.access_token)) return null
    const refresh = candidate.refresh_token
    return {
      access_token: candidate.access_token,
      refresh_token: isToken(refresh) ? refresh : null,
    }
  } catch {
    return null
  }
}

/** `safeStorage` só funciona depois de `app.whenReady()`; chamadas tardias. */
function encryptionAvailable(): boolean {
  try {
    return safeStorage.isEncryptionAvailable()
  } catch {
    return false
  }
}

/**
 * Lê a credencial cifrada. Nunca lança: arquivo ausente, corrompido ou
 * cifrado por outro usuário resulta em `null` (a UI pede nova conexão).
 */
export function readCredential(): StoredCredential | null {
  if (!encryptionAvailable()) return null
  try {
    const encrypted = fs.readFileSync(credentialPath())
    const plain = safeStorage.decryptString(encrypted)
    return parseStored(plain)
  } catch {
    return null
  }
}

/**
 * Persiste a credencial cifrada. Lança se o armazenamento seguro não estiver
 * disponível — o chamador deve informar o usuário e não gravar nada.
 */
export function saveCredential(credential: StoredCredential): void {
  if (!encryptionAvailable()) {
    throw new Error('Armazenamento seguro do sistema operacional indisponível.')
  }
  if (!isToken(credential.access_token)) {
    throw new Error('Token de acesso inválido.')
  }
  if (credential.refresh_token !== null && !isToken(credential.refresh_token)) {
    throw new Error('Token de renovação inválido.')
  }

  const payload = JSON.stringify({
    access_token: credential.access_token,
    refresh_token: credential.refresh_token,
  })
  const encrypted = safeStorage.encryptString(payload)
  const target = credentialPath()
  const temporary = `${target}.tmp`

  fs.mkdirSync(path.dirname(target), { recursive: true })
  fs.writeFileSync(temporary, encrypted, { mode: 0o600 })
  fs.renameSync(temporary, target)
}

/** Remove a credencial persistida. Idempotente. */
export function clearCredential(): void {
  try {
    fs.unlinkSync(credentialPath())
  } catch {
    // Arquivo já ausente: nada a fazer.
  }
}

/** Estado serializável (sem segredo) para a interface. */
export function credentialStatus(): CredentialStatus {
  const available = encryptionAvailable()
  const configured = available && readCredential() !== null
  const fromEnvironment = Boolean(process.env.GASFLOW_SERVER_ADMIN_TOKEN?.trim())
  return {
    available,
    configured,
    source: fromEnvironment ? 'environment' : configured ? 'safeStorage' : 'none',
  }
}
