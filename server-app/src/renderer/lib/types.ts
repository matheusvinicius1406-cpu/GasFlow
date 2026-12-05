/**
 * Contrato de `/api/admin/server/overview`.
 *
 * O endpoint AINDA NÃO EXISTE no backend. Enquanto não existir, a UI mostra
 * "não disponível" — nunca dados inventados. O contrato está documentado em
 * docs/server-app/ADMIN_API_CONTRACT.md.
 */

export type HealthState = 'healthy' | 'degraded' | 'down' | 'unknown'

export interface ServiceStatus {
  id: string
  name: string
  status: HealthState
  health?: string | null
  uptime_seconds?: number | null
  last_error?: string | null
  last_seen_at?: string | null
  reason?: string | null
  /** Origem real do estado (ex.: prometheus/up). */
  source?: string | null
}

export interface MetricOrigin {
  source: string
  measured_at?: string | null
  /** wsl2 = VM Linux do Home Server; nunca o hardware Windows. */
  scope?: 'wsl2' | 'backend' | string | null
  reason?: string | null
}

export interface CpuMetric extends MetricOrigin {
  percent: number | null
  cores?: number | null
}

export interface MemoryMetric extends MetricOrigin {
  total_bytes: number | null
  used_bytes: number | null
  available_bytes: number | null
  percent: number | null
}

export interface StorageMetric extends MetricOrigin {
  volume?: string | null
  total_bytes: number | null
  used_bytes: number | null
  free_bytes: number | null
  percent: number | null
}

export interface BackupDestination {
  id: string
  label: string
  status: HealthState
  last_run_at?: string | null
  last_result?: 'ok' | 'failed' | 'unknown'
  free_bytes?: number | null
  integrity?: 'ok' | 'failed' | 'unknown'
  /** Ex.: divergência de identidade do SSD pendente de reconciliação. */
  note?: string | null
}

export interface BackupRun {
  id: string
  started_at: string
  result: 'ok' | 'failed' | 'unknown'
  duration_seconds?: number | null
  size_bytes?: number | null
}

export interface CaddyEdge {
  status: HealthState
  reason?: string | null
  latency_ms?: number | null
  http_code?: number | null
  checked_at?: string | null
  source?: string | null
}

export interface ZrokOverview {
  status: HealthState
  agent: HealthState
  share_active: boolean
  share_name?: string | null
  public_url?: string | null
  public_http?: number | null
  tls?: 'ok' | 'failed' | 'unknown'
  latency_ms?: number | null
  last_check_at?: string | null
  reason?: string | null
  source?: string | null
}

export interface CloudflareOverview {
  status: HealthState
  connector: HealthState
  reason?: string | null
  source?: string | null
}

export interface LanOverview {
  address?: string | null
  https?: 'configured' | 'unknown'
}

export interface ServerAlert {
  id: string
  severity: 'info' | 'warning' | 'critical'
  message: string
  since?: string | null
}

export interface LogLine {
  id: string
  service: string
  level: 'debug' | 'info' | 'warning' | 'error'
  timestamp: string
  message: string
}

export interface ServerOverview {
  generated_at: string
  backend?: {
    status: HealthState
    version?: string | null
    uptime_seconds?: number | null
    source?: string | null
  }
  services?: ServiceStatus[]
  database?: {
    status: HealthState
    engine?: string | null
    latency_ms?: number | null
    last_backup_at?: string | null
    measured_at?: string | null
    source?: string | null
    reason?: string | null
  }
  backups?: {
    status?: HealthState
    last_run_at?: string | null
    last_result?: 'ok' | 'failed' | 'unknown' | null
    last_success_at?: string | null
    destinations?: BackupDestination[]
    history?: BackupRun[]
    source?: string | null
    reason?: string | null
  }
  monitoring?: {
    cpu?: CpuMetric
    memory?: MemoryMetric
    storage?: StorageMetric
    /** Campos legados (F3.2); a UI usa os objetos acima. */
    cpu_percent?: number | null
    memory_percent?: number | null
    storage_percent?: number | null
    alerts?: ServerAlert[]
  }
  network?: {
    local_ok?: boolean
    local_reason?: string | null
    caddy?: CaddyEdge
    tunnel?: {
      status: HealthState
      public_url?: string | null
      last_check_at?: string | null
      reason?: string | null
    }
    zrok?: ZrokOverview
    cloudflare?: CloudflareOverview
    lan?: LanOverview
  }
  whatsapp?: {
    status: HealthState
    last_seen_at?: string | null
    detail?: string | null
    source?: string | null
  }
  containers?: { available: boolean; source?: string | null; reason?: string | null }
  logs?: LogLine[]
  settings?: Array<{ key: string; label: string; value?: string | null; configured: boolean }>
}

export type OverviewState =
  | { kind: 'loading' }
  | { kind: 'ready'; data: ServerOverview }
  | { kind: 'unavailable'; reason: string }
  | { kind: 'forbidden'; reason: string }
  | { kind: 'error'; reason: string }
