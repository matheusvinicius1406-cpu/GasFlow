/**
 * geo — matemática e qualidade de localização (módulo puro).
 *
 * Regra de produto (Fase 4): o app NUNCA apresenta uma posição antiga como se
 * fosse atual, nem uma distância que não tenha sido calculada por uma fonte
 * confiável. Aqui vivem apenas:
 * - validação de coordenadas;
 * - distância geodésica (haversine) — sempre rotulada como "linha reta";
 * - avaliação de idade/precisão de uma leitura de GPS.
 *
 * Nada aqui define rota, ETA ou endereço: isso exige um provedor de rotas
 * (OSRM/Valhalla) ou geocodificação, ambos opcionais e documentados no
 * relatório docs/driver-pro/RELATORIO-APRIMORAMENTO-DRIVER.md.
 *
 * Sem imports de React Native → testável em node --test.
 */

export interface Coordinates {
  latitude: number;
  longitude: number;
}

/** Leitura de GPS já normalizada (independente da lib que a produziu). */
export interface LocationFix extends Coordinates {
  /** Raio de incerteza em metros (null quando a lib não informa). */
  accuracy: number | null;
  /** Epoch ms da captura NO APARELHO (não do servidor). */
  timestamp: number;
  speed?: number | null;
  bearing?: number | null;
}

/** Idade máxima padrão antes de a leitura ser considerada desatualizada. */
export const DEFAULT_MAX_AGE_MS = 120_000; // 2 minutos

/** Precisão máxima padrão para considerar a leitura utilizável. */
export const DEFAULT_ACCURACY_THRESHOLD_M = 100;

const EARTH_RADIUS_M = 6_371_008.8;

/** Coordenada plausível? (evita NaN, null e valores fora do planeta) */
export function isValidCoordinates(value: Partial<Coordinates> | null | undefined): value is Coordinates {
  if (!value) return false;
  const { latitude, longitude } = value;
  return (
    typeof latitude === "number" &&
    typeof longitude === "number" &&
    Number.isFinite(latitude) &&
    Number.isFinite(longitude) &&
    latitude >= -90 &&
    latitude <= 90 &&
    longitude >= -180 &&
    longitude <= 180
  );
}

function toRadians(degrees: number): number {
  return (degrees * Math.PI) / 180;
}

/**
 * Distância geodésica (haversine) em metros. Devolve `NaN` para coordenadas
 * inválidas — quem chama decide o que mostrar, nunca "0 km" por engano.
 */
export function haversineMeters(a: Partial<Coordinates> | null, b: Partial<Coordinates> | null): number {
  if (!isValidCoordinates(a) || !isValidCoordinates(b)) return Number.NaN;

  const dLat = toRadians(b.latitude - a.latitude);
  const dLon = toRadians(b.longitude - a.longitude);
  const lat1 = toRadians(a.latitude);
  const lat2 = toRadians(b.latitude);

  const h =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) * Math.sin(dLon / 2);

  return 2 * EARTH_RADIUS_M * Math.asin(Math.min(1, Math.sqrt(h)));
}

/**
 * Distância curta e legível em pt-BR: "85 m", "1,4 km", "12 km".
 * `null` quando o valor não é um número finito e não negativo.
 */
export function formatDistanceMeters(meters: number | null | undefined): string | null {
  if (typeof meters !== "number" || !Number.isFinite(meters) || meters < 0) return null;
  if (meters < 1000) return `${Math.round(meters)} m`;
  const km = meters / 1000;
  if (km < 10) return `${km.toFixed(1).replace(".", ",")} km`;
  return `${Math.round(km)} km`;
}

/**
 * Distância em linha reta, explicitamente rotulada. Usada só quando há as duas
 * coordenadas; NÃO é distância de rota e nunca é apresentada como ETA.
 */
export function straightLineDistance(
  from: Partial<Coordinates> | null,
  to: Partial<Coordinates> | null,
): { meters: number; label: string } | null {
  const meters = haversineMeters(from, to);
  const label = formatDistanceMeters(meters);
  if (!Number.isFinite(meters) || label === null) return null;
  return { meters, label: `${label} em linha reta` };
}

export type LocationQuality = "valid" | "imprecise" | "stale" | "unavailable";

export interface AssessOptions {
  /** Epoch ms de referência (injetado para testes). */
  now: number;
  maxAgeMs?: number;
  accuracyThresholdM?: number;
}

export interface LocationAssessment {
  quality: LocationQuality;
  /** Idade da leitura em ms (null quando não há leitura). */
  ageMs: number | null;
}

/**
 * Avalia uma leitura de GPS.
 *
 * Ordem de precedência (a mais perigosa primeiro):
 *   1. sem leitura válida      → unavailable
 *   2. idade acima do limite   → stale   (nunca mostrar posição velha como atual)
 *   3. precisão acima do limite→ imprecise
 *   4. caso contrário          → valid
 */
export function assessFix(fix: LocationFix | null | undefined, opts: AssessOptions): LocationAssessment {
  if (!fix || !isValidCoordinates(fix)) return { quality: "unavailable", ageMs: null };

  const maxAgeMs = opts.maxAgeMs ?? DEFAULT_MAX_AGE_MS;
  const threshold = opts.accuracyThresholdM ?? DEFAULT_ACCURACY_THRESHOLD_M;

  const timestampOk = Number.isFinite(fix.timestamp) && fix.timestamp > 0;
  // Relógio adiantado (timestamp no futuro) não invalida a leitura, mas também
  // não pode gerar idade negativa: normaliza para 0.
  const ageMs = timestampOk ? Math.max(0, opts.now - fix.timestamp) : Number.POSITIVE_INFINITY;

  if (!timestampOk || ageMs > maxAgeMs) return { quality: "stale", ageMs: Number.isFinite(ageMs) ? ageMs : null };

  if (typeof fix.accuracy !== "number" || !Number.isFinite(fix.accuracy) || fix.accuracy > threshold) {
    return { quality: "imprecise", ageMs };
  }

  return { quality: "valid", ageMs };
}
