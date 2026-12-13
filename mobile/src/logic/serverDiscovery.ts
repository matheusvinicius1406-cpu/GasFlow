/**
 * serverDiscovery — descobre o servidor GasFlow sem IP gravado no APK (Fase D).
 *
 * O endereço IP muda com DHCP, troca de Wi-Fi e roteador. Por isso o app
 * pergunta ao endpoint público (HTTPS) qual é a identidade e quais são os
 * endpoints LAN **atuais**:
 *
 *   GET {base}/.well-known/gasflow-server.json
 *
 * O documento traz `server_id` e `fingerprint`. O primeiro contato fixa o
 * `server_id` (TOFU); depois disso o app recusa um servidor diferente, mesmo
 * que responda no IP certo.
 *
 * Módulo **puro** (fetch injetado, sem RN) para rodar em `node --test`.
 */

import type { ConnectionCandidate } from "./connection";

export const WELL_KNOWN_PATH = "/.well-known/gasflow-server.json";
export const DISCOVERY_TIMEOUT_MS = 3_000;

export interface ServerIdentity {
  schema: string;
  serverId: string;
  name: string;
  apiVersion: string;
  publicEndpoint: string;
  lanEndpoints: string[];
  fingerprint: string;
}

/** Storage do `server_id` fixado (Keystore em produção, memória em teste). */
export interface ServerPinStorage {
  get(): Promise<string | null>;
  set(serverId: string): Promise<void>;
}

export interface KeychainLike {
  getGenericPassword(options: { service: string }): Promise<false | { password?: string }>;
  setGenericPassword(user: string, password: string, options: { service: string }): Promise<unknown>;
}

const PIN_SERVICE = "gasflow.driver.server.id";
const PIN_USER = "server";

export function createMemoryServerPinStorage(): ServerPinStorage {
  let value: string | null = null;
  return {
    async get() {
      return value;
    },
    async set(serverId: string) {
      value = serverId;
    },
  };
}

export function createKeychainServerPinStorage(keychain: KeychainLike): ServerPinStorage {
  return {
    async get() {
      const entry = await keychain.getGenericPassword({ service: PIN_SERVICE }).catch(() => false);
      return entry && typeof entry === "object" ? (entry.password ?? null) : null;
    },
    async set(serverId: string) {
      await keychain.setGenericPassword(PIN_USER, serverId, { service: PIN_SERVICE });
    },
  };
}

let currentPin: ServerPinStorage = createMemoryServerPinStorage();

export function setServerPinStorage(storage: ServerPinStorage): void {
  currentPin = storage;
}

export function getServerPinStorage(): ServerPinStorage {
  return currentPin;
}

function isLoopback(url: string): boolean {
  return /^https?:\/\/(localhost|127\.|0\.0\.0\.0|10\.0\.2\.2)(:|[/]|$)/i.test(url);
}

function normalizeUrl(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  const url = raw.trim().replace(/\/+$/, "");
  if (!/^https?:\/\/[^\s]+$/i.test(url)) return null;
  if (isLoopback(url)) return null;
  return url;
}

/**
 * Valida o documento de descoberta.
 * `null` = documento inválido/incompatível; o app não usa nada dele.
 */
export function parseServerIdentity(raw: unknown): ServerIdentity | null {
  if (!raw || typeof raw !== "object") return null;
  const body = raw as Record<string, unknown>;
  const schema = typeof body.schema === "string" ? body.schema : "";
  if (!schema.startsWith("gasflow.server.")) return null;

  const serverId = typeof body.server_id === "string" ? body.server_id.trim() : "";
  if (serverId.length < 8 || serverId.length > 64) return null;

  const fingerprint = typeof body.fingerprint === "string" ? body.fingerprint.trim() : "";
  if (!/^sha256:[0-9a-f]{64}$/i.test(fingerprint)) return null;

  const lan = Array.isArray(body.lan_endpoints)
    ? body.lan_endpoints.map(normalizeUrl).filter((value): value is string => Boolean(value))
    : [];

  return {
    schema,
    serverId,
    name: typeof body.name === "string" ? body.name.slice(0, 120) : "",
    apiVersion: typeof body.api_version === "string" ? body.api_version : "",
    publicEndpoint: normalizeUrl(body.public_endpoint) ?? "",
    lanEndpoints: Array.from(new Set(lan)),
    fingerprint,
  };
}

/**
 * Confere o pino de identidade.
 * Sem pino (primeiro contato) → confia e o chamador grava o `server_id`.
 */
export function isTrustedServer(identity: ServerIdentity, pinnedServerId: string | null): boolean {
  if (!pinnedServerId) return true;
  return pinnedServerId === identity.serverId;
}

async function fetchJson(fetchFn: typeof fetch, url: string): Promise<unknown> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), DISCOVERY_TIMEOUT_MS);
  try {
    const res = await fetchFn(url, { signal: controller.signal });
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Consulta o documento de descoberta de um endpoint já conhecido.
 * Nunca lança; devolve `null` em timeout, HTTP inválido ou identidade recusada.
 */
export async function fetchServerIdentity(
  fetchFn: typeof fetch,
  baseUrl: string,
  pinnedServerId: string | null = null,
): Promise<ServerIdentity | null> {
  const base = normalizeUrl(baseUrl) ?? (baseUrl ?? "").trim().replace(/\/+$/, "");
  if (!base) return null;
  const identity = parseServerIdentity(await fetchJson(fetchFn, `${base}${WELL_KNOWN_PATH}`));
  if (!identity) return null;
  if (!isTrustedServer(identity, pinnedServerId)) return null;
  return identity;
}

/** Candidatos LAN anunciados pelo servidor (o público já é candidato fixo). */
export function lanCandidates(identity: ServerIdentity): ConnectionCandidate[] {
  return identity.lanEndpoints.map((baseUrl) => ({ baseUrl, mode: "lan" as const }));
}

/** Junta candidatos por URL, mantendo a ordem de preferência e sem duplicar. */
export function mergeCandidates(
  primary: ConnectionCandidate[],
  extra: ConnectionCandidate[] = [],
): ConnectionCandidate[] {
  const seen = new Set<string>();
  const merged: ConnectionCandidate[] = [];
  for (const candidate of [...primary, ...extra]) {
    const key = (candidate.baseUrl ?? "").replace(/\/+$/, "").toLowerCase();
    if (!key || seen.has(key)) continue;
    seen.add(key);
    merged.push(candidate);
  }
  return merged;
}

export interface DiscoveryResult {
  identity: ServerIdentity | null;
  candidates: ConnectionCandidate[];
  /** `true` quando o `server_id` acabou de ser fixado (primeiro contato). */
  pinnedNow: boolean;
}

/**
 * Busca a identidade a partir de endpoints conhecidos e devolve os candidatos.
 *
 * Ordem das fontes: `seedUrls` (último servidor usado, se houver) e depois o
 * endpoint público. O primeiro documento válido vence — inclusive para o pino.
 */
export async function discoverServer(
  fetchFn: typeof fetch,
  seedUrls: string[],
  storage: ServerPinStorage = currentPin,
): Promise<DiscoveryResult> {
  const pinned = await storage.get().catch(() => null);
  for (const seed of seedUrls) {
    if (!seed) continue;
    const identity = await fetchServerIdentity(fetchFn, seed, pinned);
    if (!identity) continue;
    let pinnedNow = false;
    if (!pinned) {
      await storage.set(identity.serverId).catch(() => undefined);
      pinnedNow = true;
    }
    return { identity, candidates: lanCandidates(identity), pinnedNow };
  }
  return { identity: null, candidates: [], pinnedNow: false };
}
