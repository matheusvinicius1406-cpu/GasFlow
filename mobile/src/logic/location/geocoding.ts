/**
 * geocoding — coordenada → endereço (Fase 4), opt-in e self-hosted.
 *
 * DECISÃO DE PRODUTO (política do OpenStreetMap, verificada em 04/12/2026):
 * a instância pública `nominatim.openstreetmap.org` NÃO deve ser usada por
 * "package/vehicle tracking applications" — a política exige serviço próprio
 * para esse caso. Portanto:
 *
 * - o serviço nasce DESLIGADO (`baseUrl: null` ⇒ `reverse()` devolve null);
 * - o `baseUrl` aponta para o Nominatim do próprio projeto (ou para um proxy
 *   no backend, que também resolve o User-Agent e o cache compartilhado);
 * - nada de autocomplete, busca em grade ou consultas periódicas em massa;
 * - limite de 1 requisição/segundo por instância, com cache local;
 * - atribuição OSM/ODbL obrigatória na UI quando um resultado é exibido.
 *
 * Módulo puro: fetch/relógio/sleep injetados → node --test.
 */

export const NOMINATIM_ATTRIBUTION = "© OpenStreetMap contributors (ODbL)";

export interface GeocodeResult {
  displayName: string;
  latitude: number;
  longitude: number;
  attribution: string;
}

export interface GeocodingConfig {
  /** Base do Nominatim do projeto. `null`/vazio ⇒ serviço desligado. */
  baseUrl: string | null;
  /**
   * User-Agent identificando o app + contato. Obrigatório pela política do
   * OSM. Em React Native o header pode ser sobrescrito pela plataforma — por
   * isso o caminho recomendado em produção é o proxy do backend.
   */
  userAgent: string | null;
  /** E-mail de contato (opcional, enviado como query `email`). */
  email?: string | null;
  /** Idioma do resultado (ex.: "pt-BR"). */
  language?: string;
  /** Intervalo mínimo entre requisições (default 1000 ms — política OSM). */
  minIntervalMs?: number;
  /** TTL do cache local (default 24 h). */
  cacheTtlMs?: number;
  /** Entradas máximas do cache (default 200). */
  cacheMaxEntries?: number;
  /** Timeout da requisição (default 8 s). */
  timeoutMs?: number;
}

export interface GeocodingDeps {
  fetchFn: typeof fetch;
  now?: () => number;
  sleep?: (ms: number) => Promise<void>;
}

export const DEFAULT_MIN_INTERVAL_MS = 1_000;
export const DEFAULT_CACHE_TTL_MS = 24 * 60 * 60 * 1000;
export const DEFAULT_CACHE_MAX_ENTRIES = 200;
export const DEFAULT_TIMEOUT_MS = 8_000;

function defaultSleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/** URL de reverse geocoding (formato jsonv2, sem addressdetails extras). */
export function buildReverseUrl(
  baseUrl: string,
  latitude: number,
  longitude: number,
  opts: { language?: string; email?: string | null } = {},
): string {
  const base = baseUrl.replace(/\/+$/, "");
  const params = new URLSearchParams({
    format: "jsonv2",
    lat: String(latitude),
    lon: String(longitude),
    zoom: "18",
  });
  if (opts.language) params.set("accept-language", opts.language);
  if (opts.email) params.set("email", opts.email);
  return `${base}/reverse?${params.toString()}`;
}

/** Cache com expiração e teto de entradas (FIFO na inserção mais antiga). */
class GeocodeCache {
  private entries = new Map<string, { value: GeocodeResult; expiresAt: number }>();
  private ttlMs: number;
  private maxEntries: number;

  constructor(ttlMs: number, maxEntries: number) {
    this.ttlMs = ttlMs;
    this.maxEntries = maxEntries;
  }

  get(key: string, now: number): GeocodeResult | null {
    const hit = this.entries.get(key);
    if (!hit) return null;
    if (hit.expiresAt <= now) {
      this.entries.delete(key);
      return null;
    }
    return hit.value;
  }

  set(key: string, value: GeocodeResult, now: number): void {
    if (this.maxEntries <= 0) return;
    if (this.entries.size >= this.maxEntries) {
      const oldest = this.entries.keys().next().value;
      if (oldest !== undefined) this.entries.delete(oldest);
    }
    this.entries.set(key, { value, expiresAt: now + this.ttlMs });
  }

  get size(): number {
    return this.entries.size;
  }
}

export class GeocodingService {
  private cache: GeocodeCache;
  private lastRequestAt = Number.NEGATIVE_INFINITY;
  /** Serializa chamadas: nunca dispara em paralelo (limite de 1 req/s). */
  private chain: Promise<unknown> = Promise.resolve();
  private fetchFn: typeof fetch;
  private now: () => number;
  private sleep: (ms: number) => Promise<void>;
  private config: GeocodingConfig;

  constructor(config: GeocodingConfig, deps: GeocodingDeps) {
    this.config = config;
    this.cache = new GeocodeCache(
      config.cacheTtlMs ?? DEFAULT_CACHE_TTL_MS,
      config.cacheMaxEntries ?? DEFAULT_CACHE_MAX_ENTRIES,
    );
    this.fetchFn = deps.fetchFn;
    this.now = deps.now ?? (() => Date.now());
    this.sleep = deps.sleep ?? defaultSleep;
  }

  /** Só liga com base própria e User-Agent identificável (exigência do OSM). */
  get enabled(): boolean {
    const base = (this.config.baseUrl ?? "").trim();
    const ua = (this.config.userAgent ?? "").trim();
    return base.length > 0 && ua.length > 0 && /^https?:\/\//i.test(base);
  }

  get cachedEntries(): number {
    return this.cache.size;
  }

  /**
   * Endereço da coordenada, ou `null`.
   *
   * Nunca lança: falha de rede, timeout, resposta inválida e serviço desligado
   * caem todos em `null` — a tela mostra "endereço não disponível" (o app não
   * pode ficar inutilizável por causa de geocodificação).
   */
  reverse(latitude: number, longitude: number): Promise<GeocodeResult | null> {
    if (!this.enabled) return Promise.resolve(null);
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return Promise.resolve(null);

    const key = `${latitude.toFixed(4)},${longitude.toFixed(4)}`;
    const cached = this.cache.get(key, this.now());
    if (cached) return Promise.resolve(cached);

    const run = this.chain.then(() => this.doReverse(key, latitude, longitude));
    this.chain = run.catch(() => undefined);
    return run;
  }

  private async doReverse(key: string, latitude: number, longitude: number): Promise<GeocodeResult | null> {
    // Recheca o cache: outra chamada pode ter resolvido a mesma coordenada
    // enquanto esta esperava a vez na fila.
    const cached = this.cache.get(key, this.now());
    if (cached) return cached;

    const minInterval = this.config.minIntervalMs ?? DEFAULT_MIN_INTERVAL_MS;
    const wait = this.lastRequestAt + minInterval - this.now();
    if (Number.isFinite(wait) && wait > 0) await this.sleep(wait);

    const base = (this.config.baseUrl ?? "").trim();
    const userAgent = (this.config.userAgent ?? "").trim();
    const url = buildReverseUrl(base, latitude, longitude, {
      language: this.config.language,
      email: this.config.email,
    });

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.config.timeoutMs ?? DEFAULT_TIMEOUT_MS);
    try {
      this.lastRequestAt = this.now();
      const res = await this.fetchFn(url, {
        method: "GET",
        headers: { Accept: "application/json", "User-Agent": userAgent },
        signal: controller.signal,
      });
      if (!res.ok) return null;

      const data = (await res.json()) as {
        display_name?: string;
        lat?: string;
        lon?: string;
      };
      if (!data || typeof data.display_name !== "string" || !data.display_name.trim()) return null;

      const parsedLat = Number(data.lat);
      const parsedLon = Number(data.lon);
      const result: GeocodeResult = {
        displayName: data.display_name.trim(),
        latitude: Number.isFinite(parsedLat) ? parsedLat : latitude,
        longitude: Number.isFinite(parsedLon) ? parsedLon : longitude,
        attribution: NOMINATIM_ATTRIBUTION,
      };
      this.cache.set(key, result, this.now());
      return result;
    } catch {
      // timeout/abort/rede/JSON inválido — o app não depende disso para operar.
      return null;
    } finally {
      clearTimeout(timer);
    }
  }
}
