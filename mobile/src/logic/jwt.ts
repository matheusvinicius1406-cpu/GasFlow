/**
 * jwt — leitura NÃO verificada do payload do access token (módulo puro).
 *
 * Uso exclusivo: decidir quando renovar proativamente. A assinatura é
 * verificada pelo backend em cada requisição — aqui só olhamos `exp`.
 *
 * Sem `atob` (Hermes não garante a API) e sem dependências: decodificador
 * base64url próprio. Payload não-UTF8/ inválido devolve `null`; nunca lança e
 * nunca registra o token.
 */

export interface JwtPayload {
  /** Expiração em segundos desde a epoch. */
  exp?: number;
  platform?: string;
  [claim: string]: unknown;
}

const BASE64_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

function decodeBase64Url(input: string): string {
  let value = input.replace(/-/g, "+").replace(/_/g, "/");
  while (value.length % 4 !== 0) value += "=";
  value = value.replace(/=+$/, "");

  let output = "";
  let buffer = 0;
  let bits = 0;
  for (const char of value) {
    const index = BASE64_ALPHABET.indexOf(char);
    if (index === -1) return "";
    buffer = (buffer << 6) | index;
    bits += 6;
    if (bits >= 8) {
      bits -= 8;
      output += String.fromCharCode((buffer >> bits) & 0xff);
    }
  }
  return output;
}

/** Payload do JWT, ou `null` quando o token não tem 3 partes/JSON válido. */
export function decodeJwtPayload(token: string | null | undefined): JwtPayload | null {
  if (typeof token !== "string") return null;
  const parts = token.split(".");
  if (parts.length !== 3 || !parts[1]) return null;
  try {
    const json = decodeBase64Url(parts[1]);
    if (!json) return null;
    const parsed = JSON.parse(json) as unknown;
    if (!parsed || typeof parsed !== "object") return null;
    return parsed as JwtPayload;
  } catch {
    return null;
  }
}

/** Expiração em epoch ms. `null` para token opaco/sem `exp` válido. */
export function jwtExpiresAtMs(token: string | null | undefined): number | null {
  const payload = decodeJwtPayload(token);
  const exp = payload?.exp;
  if (typeof exp !== "number" || !Number.isFinite(exp) || exp <= 0) return null;
  return exp * 1000;
}

/**
 * O token deve ser renovado agora?
 *
 * - token opaco/sem `exp` → `false` (a renovação acontece no 401);
 * - dentro da margem (`skewMs`, default 2 min) → `true`.
 */
export function needsRefresh(
  token: string | null | undefined,
  now: number,
  skewMs = 120_000,
): boolean {
  const expiresAt = jwtExpiresAtMs(token);
  if (expiresAt === null) return false;
  return expiresAt - now <= skewMs;
}
