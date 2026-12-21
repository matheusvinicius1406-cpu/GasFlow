/**
 * Proteção das credenciais do Desktop.
 *
 * Problema encontrado na auditoria: `settings.json` guardava `gasflowToken`,
 * `backendAdminPassword`, `waApiKey` e `relayToken` em **texto puro**, e a senha
 * do admin ainda era escrita em `LOGIN.txt`, no mesmo diretório, legível por
 * qualquer processo do usuário. Qualquer backup do perfil, sincronização de
 * pasta ou leitura casual entrega todos os segredos.
 *
 * Solução: os segredos saem do `settings.json` e vão para `secrets.bin`,
 * cifrado pelo `safeStorage` do Electron (DPAPI no Windows). O `settings.json`
 * continua legível e não-sensível.
 *
 * Por que a criptografia é injetada (`SecretCrypto`) em vez de importar o
 * Electron aqui: estes caminhos precisam ser testáveis sem GUI, e um teste não
 * deve depender de um chaveiro do sistema operacional.
 *
 * O que este módulo **não** faz: autenticar ninguém. `safeStorage` protege o
 * segredo em repouso; a autenticação continua sendo do servidor (JWT) — é
 * exatamente o erro que a documentação do Electron alerta para não cometer.
 */

import * as path from "node:path";

/** Nome dos campos sensíveis tratados por este módulo. */
export const SECRET_FIELDS = [
  "gasflowToken",
  "backendAdminPassword",
  "waApiKey",
  "relayToken",
  // Credenciais de serviço INDEPENDENTES da chave WhatsApp (menor privilégio):
  // o agente de impressão e o relay de localização não herdam `waApiKey`.
  "printServiceKey",
  "relayServiceKey",
  // Credencial de serviço do AGENTE de integrações (escopo integration.agent):
  // única identidade que recebe auth_config cifrado do backend para scraping.
  "agentServiceKey",
  // Credencial de DISPOSITIVO (modo central): emitida pelo administrador do
  // Home Server, nunca gerada nesta máquina. Substitui as chaves locais
  // quando o Desktop é cliente do servidor central.
  "deviceServiceKey",
] as const;

export type SecretField = (typeof SECRET_FIELDS)[number];

/** Arquivo onde ficam os segredos cifrados (ao lado do settings.json). */
export const SECRETS_FILENAME = "secrets.bin";

export interface SecretCrypto {
  /** `false` quando o SO não oferece armazenamento seguro utilizável. */
  isAvailable(): boolean;
  /** Cifra e devolve base64. */
  encrypt(plain: string): string;
  /** Decifra um base64 produzido por `encrypt`. */
  decrypt(encoded: string): string;
}

export interface SecretIo {
  readText(file: string): string | null;
  writeText(file: string, content: string): void;
  exists(file: string): boolean;
  remove(file: string): void;
}

export function secretsPath(userData: string): string {
  return path.join(userData, SECRETS_FILENAME);
}

/** Formato do arquivo: `{ "<campo>": "<base64>", ... }`. */
function parseSecretsFile(raw: string | null): Record<string, string> {
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const out: Record<string, string> = {};
    for (const [key, value] of Object.entries(parsed as Record<string, unknown>)) {
      if (typeof value === "string" && value.length > 0) out[key] = value;
    }
    return out;
  } catch {
    // Arquivo corrompido: melhor perder o segredo (reauth) que travar o app.
    return {};
  }
}

/**
 * Lê os segredos cifrados e devolve o mapa em claro.
 *
 * Devolve `{}` quando o armazenamento seguro não está disponível ou o arquivo
 * não existe — nunca lança, porque o boot do app não pode depender disso.
 */
export function readSecrets(
  userData: string,
  crypto: SecretCrypto,
  io: SecretIo,
): Partial<Record<SecretField, string>> {
  if (!crypto.isAvailable()) return {};
  const file = secretsPath(userData);
  if (!io.exists(file)) return {};
  const stored = parseSecretsFile(io.readText(file));
  const out: Partial<Record<SecretField, string>> = {};
  for (const field of SECRET_FIELDS) {
    const encoded = stored[field];
    if (!encoded) continue;
    try {
      const plain = crypto.decrypt(encoded);
      if (plain) out[field] = plain;
    } catch {
      // Segredo de outra máquina/usuário (DPAPI é por perfil): descarta só ele.
    }
  }
  return out;
}

/**
 * Grava os segredos cifrados e devolve `true` em caso de sucesso.
 *
 * Campos vazios são removidos do arquivo (não grava ciphertext de string vazia).
 */
export function writeSecrets(
  userData: string,
  secrets: Partial<Record<SecretField, string>>,
  crypto: SecretCrypto,
  io: SecretIo,
): boolean {
  if (!crypto.isAvailable()) return false;
  const payload: Record<string, string> = {};
  for (const field of SECRET_FIELDS) {
    const value = secrets[field];
    if (typeof value === "string" && value.length > 0) {
      payload[field] = crypto.encrypt(value);
    }
  }
  try {
    io.writeText(secretsPath(userData), JSON.stringify(payload));
    return true;
  } catch {
    return false;
  }
}

export interface MigrationResult {
  /** Configuração sem os segredos em claro. */
  settings: Record<string, unknown>;
  /** `true` quando o settings.json precisa ser regravado. */
  changed: boolean;
  /** `true` quando havia segredo em texto puro e o armazenamento seguro falhou. */
  blocked: boolean;
}

/**
 * Remove os segredos em claro do objeto de configuração.
 *
 * `blocked=true` significa: havia segredo em texto puro, o armazenamento seguro
 * não está disponível e — por isso — o valor foi **mantido** onde já estava.
 * Apagar sem conseguir cifrar deixaria o usuário sem acesso; manter é o mal
 * menor, mas o chamador deve registrar o aviso.
 */
export function stripPlaintextSecrets(
  settings: Record<string, unknown>,
  cryptoAvailable: boolean,
): MigrationResult {
  const next: Record<string, unknown> = { ...settings };
  let changed = false;
  let blocked = false;
  for (const field of SECRET_FIELDS) {
    const value = next[field];
    if (typeof value !== "string" || value.length === 0) continue;
    if (cryptoAvailable) {
      delete next[field];
      changed = true;
    } else {
      blocked = true;
    }
  }
  return { settings: next, changed, blocked };
}

/** Extrai os segredos presentes em claro na configuração. */
export function extractPlaintextSecrets(
  settings: Record<string, unknown>,
): Partial<Record<SecretField, string>> {
  const out: Partial<Record<SecretField, string>> = {};
  for (const field of SECRET_FIELDS) {
    const value = settings[field];
    if (typeof value === "string" && value.length > 0) out[field] = value;
  }
  return out;
}

/**
 * Conteúdo do `LOGIN.txt` **sem a senha**.
 *
 * Antes o arquivo trazia a senha do admin em texto puro. Ele existia para o
 * operador descobrir a senha gerada no primeiro boot — isso agora é feito uma
 * única vez na tela de configurações, a partir do armazenamento seguro.
 */
export const LOGIN_NOTICE_TEXT =
  "GasFlow Desktop\n\n" +
  "A senha do painel não é mais gravada em disco em texto puro.\n" +
  "Use o botão \"Mostrar senha do painel\" nas configurações do app\n" +
  "(disponível após desbloquear o cofre local do Windows).\n";
