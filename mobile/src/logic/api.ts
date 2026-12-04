/**
 * api — cliente HTTP do App do Entregador.
 *
 * O entregador NÃO tem mais login próprio: autentica na **auth principal**
 * (`POST /auth/login`), herdando o gate de `must_change_password` no HTTP e no
 * WebSocket. As rotas do app vivem em `/driver/*` (namespace novo, escopado por
 * tenant + driver). O login antigo (`/auth/mobile/login`, `/api/v1/driver/*`)
 * continua no backend marcado `# LEGACY`, mas o app migrado não o usa.
 *
 * Funções puras: baseUrl/fetch/token injetados — testável em node --test.
 *
 *   POST /auth/login            → { access_token, refresh_token, user, role }
 *   GET  /auth/me               → { id, username, role, must_change_password }
 *   POST /auth/change-password  → limpa a flag de troca
 *   GET  /driver/deliveries     → { deliveries: [...] }
 *   GET  /driver/me             → perfil + janela LGPD + cadência
 */

// ── Gate de troca de senha ───────────────────────────────────

/**
 * Lançada quando o backend recusa uma rota por troca de senha pendente
 * (`403` + `X-GasFlow-Password-Change-Required: 1`, ou `detail` equivalente
 * quando o header não atravessa o proxy). O app trata como **estado**, não erro.
 */
export class PasswordChangeRequiredError extends Error {
  constructor() {
    super("Password change required");
    this.name = "PasswordChangeRequiredError";
  }
}

function passwordChangeRequired(res: Response, detail: unknown): boolean {
  if (res.status !== 403) return false;
  if (res.headers?.get?.("X-GasFlow-Password-Change-Required") === "1") return true;
  return (detail as { detail?: string } | null)?.detail === "Password change required";
}

// ── Tipos ────────────────────────────────────────────────────

export interface OperatorUser {
  id: string;
  username: string;
  email?: string;
  display_name?: string;
  must_change_password?: boolean;
}

export interface LoginResult {
  access_token: string;
  refresh_token: string;
  /** Compat: backends antigos devolvem só `token` (opaco). */
  token?: string;
  role: string;
  tenant_id: string;
  user: OperatorUser;
}

export interface MeDTO {
  id: string;
  username: string;
  display_name?: string;
  role: string;
  tenant_id: string;
  permissions?: string[];
  must_change_password: boolean;
}

export interface DeliveryDTO {
  delivery_id: string;
  customer_name: string;
  address: string;
  phone?: string;
  status: string;
}

import type { DriverAvailability } from "./availability";

export type { DriverAvailability } from "./availability";

export interface DriverMeDTO {
  driver_id: string;
  name: string;
  phone: string;
  status: string;
  active: boolean;
  tenant_id: string;
  tracking_interval_seconds: number;
  /** Janela LGPD "HH:MM-HH:MM" — mesma regra reforçada no ingest (403 fora dela). */
  work_hours?: string | null;
  /** Fase 7.5: distância percorrida hoje (km), calculada do histórico. */
  today_distance_km?: number;
}

function baseUrlClean(baseUrl: string): string {
  return baseUrl.replace(/\/+$/, "");
}

async function requestJson<T>(fetchFn: typeof fetch, url: string, init: RequestInit): Promise<T> {
  const res = await fetchFn(url, init);
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    if (passwordChangeRequired(res, detail)) throw new PasswordChangeRequiredError();
    throw new Error((detail as { error?: string; detail?: string }).error ?? `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

// ── Sessão (auth principal) ──────────────────────────────────

export async function operatorLogin(
  fetchFn: typeof fetch,
  baseUrl: string,
  username: string,
  password: string,
): Promise<LoginResult> {
  return requestJson<LoginResult>(fetchFn, `${baseUrlClean(baseUrl)}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    // platform=mobile: a sessão fica marcada como app do entregador (B5).
    body: JSON.stringify({ username, password, platform: "mobile" }),
  });
}

export async function fetchMe(fetchFn: typeof fetch, baseUrl: string, token: string): Promise<MeDTO> {
  return requestJson<MeDTO>(fetchFn, `${baseUrlClean(baseUrl)}/auth/me`, {
    headers: { Authorization: `Bearer ${token}` },
  });
}

export async function changePassword(
  fetchFn: typeof fetch,
  baseUrl: string,
  token: string,
  currentPassword: string,
  newPassword: string,
): Promise<{ success: boolean }> {
  return requestJson<{ success: boolean }>(fetchFn, `${baseUrlClean(baseUrl)}/auth/change-password`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });
}

// ── Entregas ─────────────────────────────────────────────────

function formatAddress(addr: unknown): string {
  if (!addr || typeof addr !== "object") return typeof addr === "string" ? addr : "";
  const a = addr as Record<string, unknown>;
  const line = [a.street, a.number].filter(Boolean).join(", ");
  const rest = [line, a.neighborhood, a.city].filter(Boolean).join(" — ");
  return rest;
}

/** Normaliza o DeliveryRecord do backend (`id`, `address` objeto) para o DTO do app. */
function toDeliveryDTO(raw: Record<string, unknown>): DeliveryDTO {
  return {
    delivery_id: String(raw.id ?? raw.delivery_id ?? ""),
    customer_name: String(raw.customer_name ?? ""),
    address: formatAddress(raw.address),
    phone: (raw.phone ?? raw.customer_phone) as string | undefined,
    status: String(raw.status ?? ""),
  };
}

export async function fetchMyDeliveries(fetchFn: typeof fetch, baseUrl: string, token: string): Promise<DeliveryDTO[]> {
  const data = await requestJson<{ deliveries: Record<string, unknown>[] }>(
    fetchFn,
    `${baseUrlClean(baseUrl)}/driver/deliveries`,
    { headers: { Authorization: `Bearer ${token}` } },
  );
  return (data.deliveries ?? []).map(toDeliveryDTO);
}

export async function fetchDriverMe(fetchFn: typeof fetch, baseUrl: string, token: string): Promise<DriverMeDTO> {
  return requestJson<DriverMeDTO>(fetchFn, `${baseUrlClean(baseUrl)}/driver/me`, {
    headers: { Authorization: `Bearer ${token}` },
  });
}

/**
 * Alterna o estado do próprio entregador (`POST /driver/availability`).
 *
 * Usa o namespace do app (auth principal). O endpoint legado
 * `/api/v1/driver/availability` não aceita o token de `/auth/login`.
 */
export async function setDriverAvailability(
  fetchFn: typeof fetch,
  baseUrl: string,
  token: string,
  status: DriverAvailability,
  reason?: string,
): Promise<{ success: boolean; status: string }> {
  return requestJson<{ success: boolean; status: string }>(
    fetchFn,
    `${baseUrlClean(baseUrl)}/driver/availability`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify(reason ? { status, reason } : { status }),
    },
  );
}

// ── Assistente de IA (API central do GasFlow) ────────────────
//
// O app NUNCA fala com provedor de IA: envia a mensagem ao backend, que aplica
// autenticação, cota, custo zero, privacidade e ferramentas. Sem token não há
// chamada; o backend responde 401/403 normalmente.

export interface AssistantReply {
  message: string;
  error: string | null;
  conversation_id: string | null;
}

export async function askAssistant(
  fetchFn: typeof fetch,
  baseUrl: string,
  token: string,
  message: string,
  conversationId?: string | null,
): Promise<AssistantReply> {
  // Sem token a chamada nem sai: o backend responderia 401 e o app não deve
  // tentar adivinhar permissão. A sessão é a mesma auth principal.
  if (!token) throw new Error("Not authenticated");
  const body: Record<string, unknown> = { message, module: "mobile.assistant" };
  if (conversationId) body.conversation_id = conversationId;
  const data = await requestJson<{
    message?: string;
    error?: string | null;
    conversation_id?: string | null;
  }>(fetchFn, `${baseUrlClean(baseUrl)}/ai/chat`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return {
    message: data.message ?? "",
    error: data.error ?? null,
    conversation_id: data.conversation_id ?? null,
  };
}

/** URL do WebSocket de realtime para o canal `driver:{driver_id}`. */
export function driverWsUrl(baseUrl: string, token: string): string {
  const clean = baseUrlClean(baseUrl).replace(/^http/, "ws");
  return `${clean}/ws?token=${encodeURIComponent(token)}`;
}

// ── Ações de entrega ─────────────────────────────────────────
//
// Namespace `/driver/*`, protegido por `require_driver` — a MESMA auth do app
// (`/auth/login`). As rotas antigas `/api/v1/driver/*` aceitavam só sessão de
// driver no banco ou JWT de escopo `mobile`, que o app não tem: respondiam 401
// em aceitar/iniciar/concluir/falhar.
//
// Cadeia de estados do backend (driver_api.py — can_* / INVALID_STATE):
// start (ASSIGNED|DISPATCHED → EN_ROUTE) · arrive (EN_ROUTE → ARRIVED) ·
// complete (ARRIVED → DELIVERED). O `arrive` é obrigatório: concluir sem
// chegar responde 400.

export type DeliveryAction = "accept" | "start" | "arrive" | "complete" | "fail";

/**
 * Payload da ação `fail`.
 *
 * O contrato do backend (`ActionRequest` em driver_api.py) é `failure_reason`.
 * Versões anteriores do app enfileiravam `{ reason }` — itens já persistidos no
 * dispositivo continuam sendo normalizados aqui para não cair em `OTHER` nem
 * mandar campo desconhecido.
 */
export function failureActionBody(payload: Record<string, unknown>): Record<string, unknown> {
  const { reason, ...rest } = payload;
  return { ...rest, failure_reason: rest.failure_reason ?? reason ?? "OTHER" };
}

/** Envia uma ação da fila. Lança em falha — o OfflineQueue decide o backoff. */
export async function postDeliveryAction(
  fetchFn: typeof fetch,
  baseUrl: string,
  token: string,
  args: { deliveryId: string; action: DeliveryAction; clientActionId: string; payload?: Record<string, unknown> },
): Promise<void> {
  const { deliveryId, action, clientActionId, payload = {} } = args;
  const clean = baseUrlClean(baseUrl);
  const path =
    action === "accept"
      ? `${clean}/driver/deliveries/${deliveryId}/accept`
      : action === "start"
        ? `${clean}/driver/deliveries/${deliveryId}/start`
        : action === "arrive"
          ? `${clean}/driver/deliveries/${deliveryId}/arrive`
          : action === "complete"
            ? `${clean}/driver/deliveries/${deliveryId}/complete`
            : `${clean}/driver/deliveries/${deliveryId}/fail`;
  const body = action === "fail" ? failureActionBody(payload) : payload;
  await requestJson<unknown>(fetchFn, path, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ ...body, idempotency_key: clientActionId }),
  });
}

// ── Rastreamento ─────────────────────────────────────────────

/** Posição no formato do ingest. */
export interface DriverLocationBody {
  latitude: number;
  longitude: number;
  accuracy?: number;
  speed?: number;
  bearing?: number;
}

/**
 * Ingest LAN da posição.
 *
 * Namespace `/driver/*` (auth principal). A rota antiga
 * `/api/v1/driver/location` exigia sessão de driver/JWT de escopo `mobile`.
 */
export async function postDriverLocation(
  fetchFn: typeof fetch,
  baseUrl: string,
  token: string,
  body: DriverLocationBody,
): Promise<{ success: boolean; throttled?: boolean }> {
  return requestJson<{ success: boolean; throttled?: boolean }>(
    fetchFn,
    `${baseUrlClean(baseUrl)}/driver/location`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

/** Posição no formato do relay (LocationPing — relay/app/main.py). */
export interface RelayPosition {
  lat: number;
  lng: number;
  speed?: number | null;
  heading?: number | null;
  accuracy?: number | null;
  recorded_at?: string | null;
}

/** Nuvem: POST no relay (fora da LAN) — auth por token compartilhado do relay. */
export async function postDriverLocationRelay(
  fetchFn: typeof fetch,
  relayBaseUrl: string,
  relayToken: string,
  args: { driverId: string; tenantId: string; positions: RelayPosition[] },
): Promise<{ accepted: number; delivered_to_desktop?: boolean }> {
  const { driverId, tenantId, positions } = args;
  return requestJson<{ accepted: number; delivered_to_desktop?: boolean }>(
    fetchFn,
    `${baseUrlClean(relayBaseUrl)}/driver/location`,
    {
      method: "POST",
      headers: { "X-Relay-Token": relayToken, "Content-Type": "application/json" },
      body: JSON.stringify({ driver_id: driverId, tenant_id: tenantId, positions }),
    },
  );
}
