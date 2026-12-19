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
  driver_id?: string | null;
}

export interface LoginResult {
  access_token: string;
  refresh_token: string;
  /** Compat: backends antigos devolvem só `token` (opaco). */
  token?: string;
  /** Vida do access token em segundos (usada para renovar antes de vencer). */
  expires_in?: number;
  /**
   * Credencial assinada do relay por entregador (Onda 2, backend #105).
   * Aditiva: ausente quando o backend não tem o segredo configurado —
   * aí o app segue no token legado/direto. Nunca é segredo compartilhado.
   */
  relay_driver_token?: string;
  role: string;
  tenant_id: string;
  user: OperatorUser;
}

/**
 * Refresh recusado pelo servidor (401). É estado de sessão, não erro de rede:
 * o app deve voltar ao login. Erros de rede NÃO entram aqui — nesse caso a
 * sessão continua válida e a fila offline preserva as ações.
 */
export class RefreshRejectedError extends Error {
  readonly status: number;

  constructor(status: number) {
    super("Refresh rejected");
    this.name = "RefreshRejectedError";
    this.status = status;
  }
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
  /**
   * Coordenada do endereço da entrega — `null` quando o backend não tem o
   * dado (nunca aproximada). Validação em `parseCoordinate`.
   */
  latitude: number | null;
  longitude: number | null;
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

/**
 * Converte um valor em número finito (ou `null`). A faixa geográfica é
 * validada em `toCoordinatePair`, que exige latitude E longitude válidas.
 */
export function parseCoordinate(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

/** Par lat/lng só quando AMBOS estão na faixa válida. */
export function toCoordinatePair(
  latitude: unknown,
  longitude: unknown,
): { latitude: number | null; longitude: number | null } {
  const lat = parseCoordinate(latitude);
  const lng = parseCoordinate(longitude);
  if (lat === null || lng === null) return { latitude: null, longitude: null };
  if (lat < -90 || lat > 90 || lng < -180 || lng > 180) {
    return { latitude: null, longitude: null };
  }
  return { latitude: lat, longitude: lng };
}

/** Erro HTTP com status preservado (mensagem idêntica à histórica). */
export class HttpError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "HttpError";
    this.status = status;
  }
}

async function requestJson<T>(fetchFn: typeof fetch, url: string, init: RequestInit): Promise<T> {
  const res = await fetchFn(url, init);
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    if (passwordChangeRequired(res, detail)) throw new PasswordChangeRequiredError();
    throw new HttpError(
      res.status,
      (detail as { error?: string; detail?: string }).error ?? `HTTP ${res.status}`,
    );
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

/**
 * Renova o par de tokens (`POST /auth/refresh` — rotação com detecção de
 * reuso no backend). 401 é terminal: a sessão deve ser encerrada.
 */
export async function refreshSession(
  fetchFn: typeof fetch,
  baseUrl: string,
  refreshToken: string,
): Promise<{
  access_token: string;
  refresh_token: string;
  expires_in?: number;
  relay_driver_token?: string;
}> {
  const res = await fetchFn(`${baseUrlClean(baseUrl)}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
  });
  if (res.status === 401) throw new RefreshRejectedError(401);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);

  const data = (await res.json()) as {
    access_token?: string;
    refresh_token?: string;
    expires_in?: number;
    // Forward-compat: se o backend passar a reemitir no refresh, o app
    // já captura. Hoje (#105) só login/QR emitem — ver docs da Onda 2.
    relay_driver_token?: string;
  };
  if (!data?.access_token || !data?.refresh_token) throw new RefreshRejectedError(0);
  return {
    access_token: data.access_token,
    refresh_token: data.refresh_token,
    expires_in: data.expires_in,
    ...(data.relay_driver_token ? { relay_driver_token: data.relay_driver_token } : {}),
  };
}

/**
 * Revoga a sessão no servidor (`POST /auth/logout`). Best-effort: o logout
 * local nunca depende da rede. Devolve `true` quando o servidor confirmou.
 */
export async function logoutSession(
  fetchFn: typeof fetch,
  baseUrl: string,
  accessToken: string,
): Promise<boolean> {
  if (!baseUrl || !accessToken) return false;
  try {
    const res = await fetchFn(`${baseUrlClean(baseUrl)}/auth/logout`, {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
    });
    return res.ok;
  } catch {
    return false;
  }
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
  const address = (raw.address ?? null) as Record<string, unknown> | null;
  const coordinate = toCoordinatePair(
    address?.lat ?? raw.latitude,
    address?.lng ?? raw.longitude,
  );
  return {
    delivery_id: String(raw.id ?? raw.delivery_id ?? ""),
    customer_name: String(raw.customer_name ?? ""),
    address: formatAddress(raw.address),
    phone: (raw.phone ?? raw.customer_phone) as string | undefined,
    status: String(raw.status ?? ""),
    latitude: coordinate.latitude,
    longitude: coordinate.longitude,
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

// ── Histórico e comprovantes (Fase 3) ────────────────────────

export interface HistoryProofDTO {
  type: string | null;
  media_count: number;
  has_signature: boolean;
}

export interface DeliveryHistoryDTO {
  id: string;
  status: string;
  customer_name: string;
  phone?: string | null;
  address?: {
    street?: string;
    number?: string;
    complement?: string;
    neighborhood?: string;
    city?: string;
    state?: string;
    zip_code?: string;
    lat?: number | null;
    lng?: number | null;
  };
  delivered_at?: string | null;
  created_at?: string | null;
  proof?: HistoryProofDTO;
}

export interface HistoryPage {
  deliveries: DeliveryHistoryDTO[];
  hasMore: boolean;
}

/** Busca uma página do histórico (só estados finais, escopado no token). */
export async function fetchDeliveryHistory(
  fetchFn: typeof fetch,
  baseUrl: string,
  token: string,
  opts: { limit?: number; offset?: number } = {},
): Promise<HistoryPage> {
  const limit = opts.limit ?? 20;
  const offset = opts.offset ?? 0;
  const data = await requestJson<{ deliveries?: DeliveryHistoryDTO[]; has_more?: boolean }>(
    fetchFn,
    `${baseUrlClean(baseUrl)}/driver/history?limit=${limit}&offset=${offset}`,
    { headers: { Authorization: `Bearer ${token}` } },
  );
  return { deliveries: data.deliveries ?? [], hasMore: Boolean(data.has_more) };
}

export type ProofKind = "PHOTO" | "SIGNATURE";

export interface ProofPick {
  uri: string;
  name: string;
  type: string;
  /** Tamanho em bytes quando conhecido pelo seletor/câmera. */
  sizeBytes?: number;
  notes?: string;
}

export interface ProofUploadDTO {
  proof_id: string;
  kind: ProofKind;
  media_type: string;
  sha256: string;
  size_bytes: number;
  width: number;
  height: number;
}

/** Erro de comprovante recusado pelo servidor (400/409/413). */
export class ProofRejectedError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ProofRejectedError";
    this.status = status;
  }
}

/**
 * Envia foto/assinatura como multipart. O servidor valida o conteúdo real
 * (Pillow), re-codifica, calcula SHA-256 e devolve o metadado.
 */
export async function uploadDeliveryProof(
  fetchFn: typeof fetch,
  baseUrl: string,
  token: string,
  deliveryId: string,
  kind: ProofKind,
  pick: ProofPick,
  formDataFactory: () => FormData = () => new FormData(),
): Promise<ProofUploadDTO> {
  const form = formDataFactory();
  const append = form.append.bind(form) as unknown as (key: string, value: unknown) => void;
  append("kind", kind);
  if (pick.notes) append("notes", pick.notes);
  append("file", { uri: pick.uri, name: pick.name, type: pick.type });

  const res = await fetchFn(
    `${baseUrlClean(baseUrl)}/driver/deliveries/${encodeURIComponent(deliveryId)}/proof`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: form as unknown as BodyInit,
    },
  );
  const detail = (await res.json().catch(() => ({}))) as { detail?: string; error?: string };
  if (!res.ok) {
    throw new ProofRejectedError(detail.detail ?? detail.error ?? `HTTP ${res.status}`, res.status);
  }
  return (detail as unknown as { proof: ProofUploadDTO }).proof;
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

/** Nuvem: POST no relay — X-Relay-Token assinado por entregador (preferido) ou legado compartilhado (dual-accept). */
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
