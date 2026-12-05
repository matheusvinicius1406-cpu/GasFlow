import fs from 'node:fs'
import path from 'node:path'
import { app } from 'electron'
import {
  buildConfig,
  parseConfigJson,
  serializeConfig,
  type ServerConfig,
} from './config-file'

export { normalizeBaseUrl } from './net'
export type { ServerConfig }

function configPath(): string {
  return path.join(app.getPath('userData'), 'server-config.json')
}

/**
 * Lê a configuração do disco. Propriedades legadas como `allowSelfSigned`
 * são ignoradas e eliminadas na próxima gravação; jamais afetam TLS.
 */
export function loadConfig(): ServerConfig {
  try {
    return parseConfigJson(fs.readFileSync(configPath(), 'utf8'))
  } catch {
    return parseConfigJson('')
  }
}

export function saveConfig(input: unknown): ServerConfig {
  const next = buildConfig(input)
  fs.mkdirSync(path.dirname(configPath()), { recursive: true })
  // Grava somente o contrato atual: a migração descarta allowSelfSigned.
  fs.writeFileSync(configPath(), serializeConfig(next), 'utf8')
  return next
}
