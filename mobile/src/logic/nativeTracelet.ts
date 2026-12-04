/**
 * nativeTracelet — liga o módulo Kotlin `GasFlowBackgroundLocation` ao
 * contrato `TraceletLike` que `backgroundTracking.ts` já consome.
 *
 * Por que este arquivo existe: `backgroundTracking.ts` é lógica pura (roda em
 * `node --test`), então ele não pode importar `react-native`. Esta é a única
 * costura que conhece o RN: expõe o módulo nativo (foreground service de
 * localização, `TrackingService.kt`) como se fosse a lib de background.
 *
 * Regras preservadas:
 * - o gate/cadência/fila continuam no `TrackingController`; nada muda aqui;
 * - o serviço só começa com ação explícita do entregador e rota ativa;
 * - o serviço mostra notificação persistente — nunca rastreamento oculto;
 * - sem o módulo (build antigo/iOS/teste) devolve `null` e o app cai no
 *   primeiro plano, como antes.
 *
 * Este arquivo NÃO é coberto por `node --test` (depende de RN). A conversão de
 * payload é feita em `toGpsPositionPayload`, exportada para inspeção isolada.
 */

import { DeviceEventEmitter, NativeModules } from "react-native";
import type {
  TraceletConfig,
  TraceletGeofenceLike,
  TraceletLike,
  TraceletLocationLike,
  TraceletSubscriptionLike,
} from "./backgroundTracking.ts";

export const NATIVE_BACKGROUND_MODULE = "GasFlowBackgroundLocation";
export const NATIVE_LOCATION_EVENT = "GasFlowLocation";

/** Payload emitido por `TrackingService.emit()` no Android. */
export interface NativeLocationPayload {
  latitude?: number;
  longitude?: number;
  accuracy?: number | null;
  speedKmh?: number | null;
  heading?: number | null;
  timestamp?: number;
  provider?: string;
  background?: boolean;
}

interface NativeBackgroundModule {
  start?: (options: Record<string, unknown>) => Promise<boolean>;
  stop?: () => Promise<boolean>;
  getStatus?: () => Promise<{ running?: boolean }>;
  isAvailable?: () => Promise<boolean>;
}

/**
 * Converte o evento nativo no formato que `backgroundTracking.toGpsPosition`
 * espera (coords + ISO timestamp). O nativo manda velocidade em km/h; o
 * contrato do app usa m/s.
 */
export function toTraceletLocation(payload: NativeLocationPayload): TraceletLocationLike {
  const speedKmh = typeof payload.speedKmh === "number" ? payload.speedKmh : undefined;
  const timestamp = typeof payload.timestamp === "number" ? payload.timestamp : Date.now();
  return {
    coords: {
      latitude: Number(payload.latitude ?? 0),
      longitude: Number(payload.longitude ?? 0),
      accuracy: typeof payload.accuracy === "number" ? payload.accuracy : undefined,
      speed: typeof speedKmh === "number" ? speedKmh / 3.6 : undefined,
      heading: typeof payload.heading === "number" ? payload.heading : undefined,
    },
    timestamp: new Date(timestamp).toISOString(),
  };
}

/**
 * Resolve o módulo nativo como `TraceletLike`. `null` quando o build não tem o
 * módulo — `createBackgroundTracking` então usa o fallback de primeiro plano.
 */
export function resolveNativeBackgroundTracking(
  modules: Record<string, unknown> | null | undefined = NativeModules as unknown as Record<string, unknown>,
): TraceletLike | null {
  const candidate = modules?.[NATIVE_BACKGROUND_MODULE] as NativeBackgroundModule | undefined;
  if (!candidate || typeof candidate.start !== "function" || typeof candidate.stop !== "function") {
    return null;
  }

  let intervalSeconds = 120;

  return {
    async ready(config: TraceletConfig) {
      const configured = Math.round((config.geo?.locationUpdateInterval ?? 0) / 1000);
      if (Number.isFinite(configured) && configured > 0) intervalSeconds = configured;
      return true;
    },
    async start() {
      return Boolean(await candidate.start?.({ intervalSeconds }));
    },
    async stop() {
      return Boolean(await candidate.stop?.());
    },
    onLocation(callback: (location: TraceletLocationLike) => void): TraceletSubscriptionLike {
      const subscription = DeviceEventEmitter.addListener(NATIVE_LOCATION_EVENT, (payload: NativeLocationPayload) => {
        callback(toTraceletLocation(payload ?? {}));
      });
      return { remove: () => subscription.remove() };
    },
    async addGeofence(_geofence: TraceletGeofenceLike) {
      // Geofencing nativo não faz parte do serviço (só captura). Devolver false
      // mantém a semântica de "não aplicado" — o controller não depende disso.
      return false;
    },
  };
}
