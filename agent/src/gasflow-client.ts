/**
 * Cliente HTTP do agente para o backend GasFlow.
 *
 * Pull model: o agente pergunta quais integrações estão "due" e entrega os
 * lotes via POST /integrations/{id}/sync-run.
 *
 * Autenticação:
 *  - `serviceKey` (X-GasFlow-Key, escopo `integration.agent`): identidade
 *    própria de menor privilégio. É o único caminho que recebe as credenciais
 *    do site (`auth_config`) pela rota dedicada
 *    GET /api/v1/integrations/agent/credentials, com lease curto e no-store.
 *  - `token` (Bearer): compatibilidade com usuário/serviço existente; a
 *    listagem administrativa NUNCA devolve `auth_config`, então scraping
 *    autenticado exige a credencial de serviço do agente.
 */

import type { AgentCredentialsLease, IntegrationConfig, SyncRunPayload } from "./types";

export interface GasFlowClientOptions {
  baseUrl: string;
  token?: string;
  serviceKey?: string;
  timeoutMs?: number;
}

/** Margem de segurança para não usar credencial perto de expirar. */
const LEASE_SAFETY_MARGIN_MS = 5_000;

export class GasFlowClient {
  private baseUrl: string;
  private token: string;
  private serviceKey: string;
  private timeoutMs: number;
  private lease: AgentCredentialsLease | null = null;
  private leaseValidUntil = 0;

  constructor(opts: GasFlowClientOptions) {
    this.baseUrl = opts.baseUrl.replace(/\/+$/, "");
    this.token = opts.token ?? "";
    this.serviceKey = opts.serviceKey ?? "";
    this.timeoutMs = opts.timeoutMs ?? 20000;
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    const authHeaders: Record<string, string> = {};
    if (this.token) authHeaders.Authorization = `Bearer ${this.token}`;
    if (this.serviceKey) authHeaders["X-GasFlow-Key"] = this.serviceKey;
    try {
      const res = await fetch(`${this.baseUrl}${path}`, {
        ...init,
        headers: {
          "Content-Type": "application/json",
          ...authHeaders,
          ...(init?.headers ?? {}),
        },
        signal: controller.signal,
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        const detail = (body as { detail?: string }).detail ?? `HTTP ${res.status}`;
        throw new Error(`GasFlow API ${path}: ${detail}`);
      }
      return body as T;
    } finally {
      clearTimeout(timer);
    }
  }

  async listIntegrations(includeInactive = false): Promise<IntegrationConfig[]> {
    const res = await this.request<{ integrations: IntegrationConfig[] }>(
      `/api/v1/integrations?include_inactive=${includeInactive ? "true" : "false"}`
    );
    return res.integrations;
  }

  /** Descarta o lease em memória (ex.: 401/403 no meio de uma rodada). */
  invalidateCredentials(): void {
    this.lease = null;
    this.leaseValidUntil = 0;
  }

  /**
   * Busca o lease de credenciais do agente. Só funciona com `serviceKey`
   * (`integration.agent`). O backend responde `Cache-Control: no-store`.
   * O lease fica apenas em memória e expira conforme `expires_at`.
   */
  async agentCredentials(force = false): Promise<IntegrationConfig[]> {
    if (!this.serviceKey) {
      throw new Error(
        "Credencial de serviço do agente (GASFLOW_AGENT_SERVICE_KEY / configure.serviceKey) não configurada."
      );
    }
    if (!force && this.lease && Date.now() < this.leaseValidUntil) {
      return this.lease.integrations;
    }
    const res = await this.request<AgentCredentialsLease>("/api/v1/integrations/agent/credentials");
    const expiresMs = Date.parse(res.expires_at);
    const serverLeaseMs = Number.isFinite(expiresMs) ? expiresMs - Date.now() : res.lease_seconds * 1000;
    const ttlMs = Math.min(res.lease_seconds * 1000, Math.max(0, serverLeaseMs));
    this.lease = res;
    this.leaseValidUntil = Date.now() + Math.max(0, ttlMs - LEASE_SAFETY_MARGIN_MS);
    return res.integrations;
  }

  /** Integração específica (com auth_config quando há serviceKey). */
  async integrationForSync(integrationId: string): Promise<IntegrationConfig> {
    if (this.serviceKey) {
      try {
        const creds = await this.agentCredentials();
        const found = creds.find((i) => i.id === integrationId);
        if (found) return found;
      } catch {
        // Sem lease (ex.: integração inativa): reporta "não encontrada" abaixo.
      }
    }
    const all = await this.listIntegrations(true);
    const found = all.find((i) => i.id === integrationId);
    if (!found) throw new Error(`integração "${integrationId}" não encontrada`);
    return found;
  }

  /** Integrações cujo intervalo de sincronização já venceu. */
  async dueIntegrations(now = new Date()): Promise<IntegrationConfig[]> {
    const all = this.serviceKey
      ? await this.agentCredentials()
      : await this.listIntegrations(false);
    return all.filter((i) => {
      if (!i.last_sync_at) return true;
      const last = new Date(i.last_sync_at).getTime();
      if (Number.isNaN(last)) return true;
      return now.getTime() - last >= i.sync_interval_minutes * 60_000;
    });
  }

  async sendSyncRun(integrationId: string, payload: SyncRunPayload): Promise<unknown> {
    return this.request(`/api/v1/integrations/${integrationId}/sync-run`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async testConnection(integrationId: string): Promise<unknown> {
    return this.request(`/api/v1/integrations/${integrationId}/test-connection`, { method: "POST" });
  }
}
