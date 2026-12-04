/**
 * provider — contrato da camada de localização (Fase 4).
 *
 * O app não fica preso a uma biblioteca: telas e hooks consomem `LocationState`
 * (um estado de produto) e a implementação concreta (hoje
 * @react-native-community/geolocation) vive em `nativeProvider.ts`.
 *
 * Estados expostos (nunca inventados):
 *   valid · imprecise · stale · permission_denied · gps_disabled · unavailable
 *
 * Um estado `stale` NUNCA é renderizado como "sua localização atual"; a UI
 * mostra a idade da última leitura.
 *
 * Módulo puro (sem React Native) → node --test.
 */

import { assessFix, type LocationFix } from "./geo.ts";

/** Estado de permissão de localização do sistema operacional. */
export type PermissionState = "granted" | "denied" | "blocked" | "unavailable";

/**
 * GPS do aparelho ligado? `null` = desconhecido.
 *
 * Sem módulo nativo (`LocationManager.isProviderEnabled`) não há como afirmar
 * nada — e o app não inventa "GPS desativado" a partir de um timeout.
 */
export type GpsState = boolean | null;

export type LocationState =
  | { kind: "valid"; fix: LocationFix; ageMs: number }
  | { kind: "imprecise"; fix: LocationFix; ageMs: number; accuracyM: number | null }
  | { kind: "stale"; fix: LocationFix; ageMs: number | null }
  | { kind: "permission_denied"; canAskAgain: boolean }
  | { kind: "gps_disabled" }
  | { kind: "unavailable"; reason: string | null };

export interface ResolveLocationInput {
  fix: LocationFix | null;
  permission: PermissionState;
  gpsEnabled?: GpsState;
  now: number;
  maxAgeMs?: number;
  accuracyThresholdM?: number;
}

/**
 * Traduz leitura + permissão + GPS no estado de produto.
 *
 * Precedência: permissão → GPS desligado → leitura (idade antes da precisão).
 * Motivo: sem permissão ou com GPS desligado não existe leitura legítima.
 */
export function resolveLocationState(input: ResolveLocationInput): LocationState {
  const { fix, permission, gpsEnabled = null, now } = input;

  if (permission === "blocked") return { kind: "permission_denied", canAskAgain: false };
  if (permission === "denied") return { kind: "permission_denied", canAskAgain: true };
  if (gpsEnabled === false) return { kind: "gps_disabled" };

  const assessment = assessFix(fix, {
    now,
    maxAgeMs: input.maxAgeMs,
    accuracyThresholdM: input.accuracyThresholdM,
  });

  if (!fix || assessment.quality === "unavailable") {
    return {
      kind: "unavailable",
      reason: permission === "unavailable" ? "Serviço de localização indisponível neste aparelho." : null,
    };
  }

  const ageMs = assessment.ageMs ?? 0;

  if (assessment.quality === "stale") return { kind: "stale", fix, ageMs: assessment.ageMs };
  if (assessment.quality === "imprecise") {
    return { kind: "imprecise", fix, ageMs, accuracyM: fix.accuracy };
  }
  return { kind: "valid", fix, ageMs };
}

/** Rótulo curto para o chip do dashboard (pt-BR, sem jargão técnico). */
export function locationStateLabel(state: LocationState | null | undefined): string {
  if (!state) return "Localização indisponível";
  switch (state.kind) {
    case "valid":
      return `Sinal bom${state.fix.accuracy ? ` (${Math.round(state.fix.accuracy)} m)` : ""}`;
    case "imprecise":
      return `Sinal fraco${state.accuracyM ? ` (${Math.round(state.accuracyM)} m)` : ""}`;
    case "stale":
      return state.ageMs === null ? "Localização desatualizada" : `Desatualizada há ${formatAge(state.ageMs)}`;
    case "permission_denied":
      return state.canAskAgain ? "Permissão de localização negada" : "Permissão bloqueada nos ajustes";
    case "gps_disabled":
      return "GPS desativado";
    default:
      return "Localizando…";
  }
}

/** Tom visual do estado (o dashboard usa para colorir o chip). */
export function locationStateTone(state: LocationState | null | undefined): "success" | "warning" | "danger" | "muted" {
  if (!state) return "muted";
  switch (state.kind) {
    case "valid":
      return "success";
    case "imprecise":
    case "stale":
      return "warning";
    case "permission_denied":
    case "gps_disabled":
      return "danger";
    default:
      return "muted";
  }
}

/** "há 2 min" / "há 45 s" — usado só para leituras antigas. */
export function formatAge(ageMs: number): string {
  const seconds = Math.max(0, Math.round(ageMs / 1000));
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.round(minutes / 60);
  return `${hours} h`;
}

/** Contrato que qualquer provedor de localização deve cumprir. */
export interface LocationProvider {
  checkPermission(): Promise<PermissionState>;
  requestPermission(): Promise<PermissionState>;
  /** null = não é possível saber sem módulo nativo. */
  isGpsEnabled(): Promise<GpsState>;
  /**
   * Leitura pontual. `maximumAge` deve ser 0 na implementação nativa: uma
   * posição em cache do sistema não pode ser apresentada como atual.
   */
  getCurrent(options?: { timeoutMs?: number }): Promise<LocationFix>;
}
