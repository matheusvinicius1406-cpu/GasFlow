/**
 * Fluxo de boot do Desktop (puro, testável sem Electron/GUI).
 *
 * Ordem obrigatória: splash → health/readiness (timeout + retry limitado) →
 * login nativo (padrão) ou restauração explícita de sessão válida → rota
 * interna permitida (`/app` ou `/admin`). Nunca cair direto no storefront
 * público (`/`, `/produtos`, `/pedir`, ...).
 */

export const READINESS_TIMEOUT_MS = 3000;
export const READINESS_MAX_ATTEMPTS = 3;
export const READINESS_RETRY_DELAY_MS = 400;
export const LOGIN_TIMEOUT_MS = 10000;

/// Prefixos de rota interna aceitos na janela Electron.
export const INTERNAL_ROUTE_PREFIXES = ["/app", "/admin"] as const;

export interface ReadinessResult {
  ok: boolean;
  attempts: number;
  detail: string;
}

export interface ReadinessOptions {
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
  maxAttempts?: number;
  retryDelayMs?: number;
  sleep?: (ms: number) => Promise<void>;
}

function defaultSleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function errorMessage(error: unknown): string {
  if (error && typeof error === "object") {
    const e = error as { name?: string; message?: string };
    if (e.name === "TimeoutError" || e.name === "AbortError") return "timeout";
    if (e.message) return e.message;
  }
  return String(error);
}

/**
 * Verifica `/health` e `/ready` com timeout por requisição e no máximo
 * `maxAttempts` tentativas. Atraso entre tentativas é fixo e limitado.
 */
export async function checkReadiness(baseUrl: string, opts: ReadinessOptions = {}): Promise<ReadinessResult> {
  const base = (baseUrl || "").replace(/\/+$/, "");
  const fetchImpl = opts.fetchImpl ?? fetch;
  const timeoutMs = Math.max(1, opts.timeoutMs ?? READINESS_TIMEOUT_MS);
  const maxAttempts = Math.max(1, Math.min(10, opts.maxAttempts ?? READINESS_MAX_ATTEMPTS));
  const retryDelayMs = Math.max(0, opts.retryDelayMs ?? READINESS_RETRY_DELAY_MS);
  const sleep = opts.sleep ?? defaultSleep;
  let detail = "sem tentativa";

  for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
    try {
      const health = await fetchImpl(`${base}/health`, {
        method: "GET",
        signal: AbortSignal.timeout(timeoutMs),
      });
      if (!health.ok) {
        detail = `health HTTP ${health.status}`;
      } else {
        const ready = await fetchImpl(`${base}/ready`, {
          method: "GET",
          signal: AbortSignal.timeout(timeoutMs),
        });
        if (ready.ok) return { ok: true, attempts: attempt, detail: "ready" };
        detail = `ready HTTP ${ready.status}`;
      }
    } catch (error) {
      detail = errorMessage(error);
    }
    if (attempt < maxAttempts) await sleep(retryDelayMs);
  }
  return { ok: false, attempts: maxAttempts, detail };
}

/**
 * Só permite mesma origem do backend configurado e caminhos internos
 * (`/app...` ou `/admin...`). Storefront público e origens externas são
 * sempre recusados — inclusive via redirect/deep link.
 */
export function isInternalAppUrl(target: string, baseUrl: string): boolean {
  if (!target || !baseUrl) return false;
  try {
    const parsed = new URL(target, baseUrl);
    const base = new URL(baseUrl);
    if (parsed.origin !== base.origin) return false;
    if (parsed.username || parsed.password) return false;
    const pathname = parsed.pathname;
    return INTERNAL_ROUTE_PREFIXES.some(
      (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
    );
  } catch {
    return false;
  }
}

/** Normaliza uma rota interna de destino; qualquer outra coisa vira `/app`. */
export function safeInternalRoute(candidate: string | null | undefined, baseUrl: string): string {
  if (!candidate) return "/app";
  if (candidate === "/app" || candidate === "/admin") return candidate;
  if (!isInternalAppUrl(candidate, baseUrl)) return "/app";
  try {
    const parsed = new URL(candidate, baseUrl);
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return "/app";
  }
}

/**
 * Extrai um deep link interno de argumentos de linha de comando ou de URL
 * `gasflow://app/...` / `gasflow://admin/...`. Retorna null se não for um
 * destino interno seguro.
 */
export function parseDeepLink(input: string | null | undefined): string | null {
  if (!input) return null;
  let value = String(input).trim();
  if (!value || value.length > 2048) return null;
  if (/[\r\n\t]/.test(value) || value.includes("\\")) return null;

  if (value.toLowerCase().startsWith("gasflow://")) {
    const rest = value.slice("gasflow://".length);
    const slash = rest.indexOf("/");
    const host = (slash === -1 ? rest : rest.slice(0, slash)).toLowerCase();
    const tail = slash === -1 ? "" : rest.slice(slash);
    if (host === "app") value = `/app${tail}`;
    else if (host === "admin") value = `/admin${tail}`;
    else return null;
  }

  if (!value.startsWith("/") || value.startsWith("//")) return null;
  if (value.includes("..")) return null;
  if (!isInternalAppUrl(value, "http://desktop.local")) return null;
  return value;
}

/** Procura o primeiro deep link interno em `argv` (ignora flags). */
export function findDeepLink(argv: readonly string[] | null | undefined): string | null {
  if (!argv) return null;
  for (const arg of argv) {
    const link = parseDeepLink(arg);
    if (link) return link;
  }
  return null;
}

export interface RestorePolicyInput {
  /** Política explícita do operador (default false = mostrar login). */
  restoreSession: boolean;
  storedToken: string | null;
  validated: boolean;
}

/**
 * Política de restauração: o padrão é SEMPRE mostrar login. Só restaura se
 * (1) a política estiver ligada, (2) houver token guardado no cofre e (3) o
 * token tiver sido validado contra `/auth/me` no boot atual.
 */
export function shouldRestoreSession(input: RestorePolicyInput): boolean {
  return input.restoreSession === true && Boolean(input.storedToken) && input.validated === true;
}

/** Valida um token de sessão contra `/auth/me` (fonte da verdade). */
export async function validateSessionToken(
  baseUrl: string,
  token: string,
  fetchImpl: typeof fetch = fetch,
  timeoutMs = READINESS_TIMEOUT_MS,
): Promise<boolean> {
  if (!token) return false;
  try {
    const res = await fetchImpl(`${baseUrl.replace(/\/+$/, "")}/auth/me`, {
      method: "GET",
      headers: { Authorization: `Bearer ${token}` },
      signal: AbortSignal.timeout(timeoutMs),
    });
    return res.ok;
  } catch {
    return false;
  }
}

export interface ShellState {
  phase: "splash" | "login" | "error";
  message: string;
}

/** Payload aceito em `shell:login` (nunca logar a senha). */
export function validateLoginPayload(payload: unknown): { ok: true; username: string; password: string } | { ok: false; error: string } {
  if (!payload || typeof payload !== "object") return { ok: false, error: "dados de login inválidos" };
  const data = payload as { username?: unknown; password?: unknown };
  const username = typeof data.username === "string" ? data.username.trim() : "";
  const password = typeof data.password === "string" ? data.password : "";
  if (!username || username.length > 100) return { ok: false, error: "informe o usuário" };
  if (!password || password.length > 200) return { ok: false, error: "informe a senha" };
  return { ok: true, username, password };
}
