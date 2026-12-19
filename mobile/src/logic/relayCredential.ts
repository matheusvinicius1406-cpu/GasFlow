/**
 * relayCredential — credencial assinada do entregador para o relay (Onda 2).
 *
 * Protocolo (PR #105, backend+relay): o BACKEND emite no login/QR um token
 * `v1.<base64url(payload)>.<base64url(hmac_sha256)>` com payload
 * `{driver_id, device_id, exp, scope:"driver.location"}` e segredo que vive
 * só no backend e no relay. O mobile NÃO assina nada e NÃO guarda segredo
 * compartilhado novo: só apresenta o token no header `X-Relay-Token` do
 * `POST /driver/location` — o mesmo header do legado, então o relay em
 * dual-accept atende apps velhos (token compartilhado) e novos (assinado).
 *
 * O que o mobile confere localmente (sem o segredo não dá para conferir a
 * assinatura — quem confere é o relay): formato v1, escopo, `driver_id`
 * igual ao da sessão e expiração (com margem). Token expirado/de outro
 * entregador/malformado NÃO é enviado: cai para o legado configurado, se
 * houver, e senão para o envio direto com JWT — nunca quebra o rastreio.
 *
 * Custódia: Keychain/Keystore em serviço próprio (`gasflow.driver.relay`),
 * igual ao refresh token. Módulo puro — testável em node --test.
 */

import type { KeychainLike } from "./tokenStorage.ts";

export const RELAY_TOKEN_VERSION = "v1";
export const RELAY_TOKEN_SCOPE = "driver.location";
/** Margem antes do `exp` para não enviar token prestes a vencer. */
export const RELAY_TOKEN_EXPIRY_SKEW_SECONDS = 60;
/**
 * Teto de sanidade do `exp`: o backend emite TTL de 24 h; token com
 * expiração absurda (anos) não é credencial legítima deste protocolo e
 * não pode ser preferido ao legado — se o TTL do backend mudar para
 * além disto, este teto precisa mudar junto.
 */
export const RELAY_TOKEN_MAX_TTL_SECONDS = 30 * 24 * 60 * 60;
/** HMAC-SHA256 = 32 bytes = 43 chars base64url (padding opcional). */
const RELAY_SIGNATURE_SHAPE = /^[A-Za-z0-9_-]{43}=?$/;

export interface RelayDriverTokenPayload {
  driver_id: string;
  device_id: string | null;
  exp: number;
  scope: string;
}

function base64UrlDecode(value: string): string | null {
  // Hermes/RN tem atob? Nem sempre. Decodificação manual, sem dependência.
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  const normalized = value.replace(/-/g, "+").replace(/_/g, "/");
  if (!/^[A-Za-z0-9+/]*={0,2}$/.test(normalized)) return null;
  const padded = normalized + "=".repeat((4 - (normalized.length % 4)) % 4);
  let binary = "";
  for (let i = 0; i < padded.length; i += 4) {
    const a = alphabet.indexOf(padded[i]);
    const b = alphabet.indexOf(padded[i + 1]);
    const c = padded[i + 2] === "=" ? 0 : alphabet.indexOf(padded[i + 2]);
    const d = padded[i + 3] === "=" ? 0 : alphabet.indexOf(padded[i + 3]);
    if (a < 0 || b < 0 || c < 0 || d < 0) return null;
    binary += String.fromCharCode((a << 2) | (b >> 4));
    if (padded[i + 2] !== "=") binary += String.fromCharCode(((b & 15) << 4) | (c >> 2));
    if (padded[i + 3] !== "=") binary += String.fromCharCode(((c & 3) << 6) | d);
  }
  // Payload é JSON UTF-8 (driver_id pode ter acento): decodifica os bytes.
  try {
    const bytes = Uint8Array.from(binary, (ch) => ch.charCodeAt(0));
    return new TextDecoder("utf-8").decode(bytes);
  } catch {
    return null;
  }
}

/** Lê o payload do token v1 (NÃO verifica assinatura — sem segredo aqui). */
export function parseRelayDriverToken(token: string | null | undefined): RelayDriverTokenPayload | null {
  if (!token || typeof token !== "string" || token.length > 1024) return null;
  const parts = token.split(".");
  if (parts.length !== 3 || parts[0] !== RELAY_TOKEN_VERSION) return null;
  // Assinatura com forma errada = relay vai recusar (401): não preferir
  // este token ao legado/direto e perder a posição no caminho.
  if (!parts[1] || !RELAY_SIGNATURE_SHAPE.test(parts[2])) return null;
  const json = base64UrlDecode(parts[1]);
  if (!json) return null;
  try {
    const payload = JSON.parse(json) as Record<string, unknown>;
    if (typeof payload.driver_id !== "string" || !payload.driver_id) return null;
    if (typeof payload.exp !== "number" || !Number.isInteger(payload.exp)) return null;
    if (payload.scope !== RELAY_TOKEN_SCOPE) return null;
    return {
      driver_id: payload.driver_id,
      device_id: typeof payload.device_id === "string" ? payload.device_id : null,
      exp: payload.exp,
      scope: payload.scope,
    };
  } catch {
    return null;
  }
}

export type RelayCredentialKind = "signed" | "legacy" | "none";

export interface RelayCredentialChoice {
  kind: RelayCredentialKind;
  /** Valor para o header X-Relay-Token ("" quando kind === "none"). */
  token: string;
}

/**
 * Escolhe a credencial do relay para este envio.
 *
 * Preferência: token assinado válido do PRÓPRIO entregador > token legado
 * compartilhado configurado no build > nenhum (chamador usa JWT direto ou
 * fila). Assinado expirado/de outro driver nunca é enviado — o relay
 * responderia 401/403 e a posição se perderia; o fallback preserva o envio
 * durante a transição (dual-accept) e depois que o legado for desligado o
 * caminho assinado é o único que resta, como deve ser.
 */
export function chooseRelayCredential(args: {
  signedToken: string | null | undefined;
  legacyToken: string | null | undefined;
  driverId: string;
  nowSeconds?: number;
}): RelayCredentialChoice {
  const now = args.nowSeconds ?? Math.floor(Date.now() / 1000);
  const payload = parseRelayDriverToken(args.signedToken);
  if (
    payload &&
    args.signedToken &&
    payload.driver_id === args.driverId &&
    payload.exp > now + RELAY_TOKEN_EXPIRY_SKEW_SECONDS &&
    payload.exp <= now + RELAY_TOKEN_MAX_TTL_SECONDS
  ) {
    return { kind: "signed", token: args.signedToken };
  }
  if (args.legacyToken) return { kind: "legacy", token: args.legacyToken };
  return { kind: "none", token: "" };
}

// ── Custódia (Keystore, serviço próprio) ─────────────────────

export interface RelayTokenStorage {
  get(): Promise<string | null>;
  set(token: string): Promise<void>;
  clear(): Promise<void>;
}

export function createMemoryRelayStorage(): RelayTokenStorage {
  let value: string | null = null;
  return {
    async get() {
      return value;
    },
    async set(token: string) {
      value = token;
    },
    async clear() {
      value = null;
    },
  };
}

const KEYCHAIN_SERVICE = "gasflow.driver.relay";
const KEYCHAIN_USER = "driver";

/** Token do relay no Keystore do Android. Produção. */
export function createKeychainRelayStorage(keychain: KeychainLike): RelayTokenStorage {
  return {
    async get() {
      const entry = await keychain.getGenericPassword({ service: KEYCHAIN_SERVICE }).catch(() => false);
      return entry && typeof entry === "object" ? (entry.password ?? null) : null;
    },
    async set(token: string) {
      await keychain.setGenericPassword(KEYCHAIN_USER, token, { service: KEYCHAIN_SERVICE });
    },
    async clear() {
      await keychain.resetGenericPassword({ service: KEYCHAIN_SERVICE }).catch(() => undefined);
    },
  };
}

let current: RelayTokenStorage = createMemoryRelayStorage();

export function setRelayTokenStorage(storage: RelayTokenStorage): void {
  current = storage;
}

export function getRelayTokenStorage(): RelayTokenStorage {
  return current;
}
