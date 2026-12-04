/**
 * nativeProvider — implementação Android da camada de localização (Fase 4).
 *
 * Único arquivo da camada que toca React Native. Trocar de biblioteca (ou
 * passar a usar Fused Location Provider) exige mudar só este adaptador: as
 * telas consomem `LocationState` e o rastreamento consome `GpsPosition`.
 *
 * Decisões:
 * - `maximumAge: 0` — o app nunca aceita posição em cache do sistema como
 *   "atual" (LGPD + confiança operacional).
 * - `enableHighAccuracy: true` e timeout curto: leitura pontual, sem deixar o
 *   GPS ligado (o rastreio contínuo é responsabilidade do TrackingController).
 * - `isGpsEnabled()` devolve `null` (desconhecido): afirmar "GPS desativado"
 *   sem módulo nativo de LocationManager seria inventar estado.
 */

import Geolocation from "@react-native-community/geolocation";
import { PermissionsAndroid, Platform } from "react-native";

import type { LocationFix } from "./geo.ts";
import type { GpsState, LocationProvider, PermissionState } from "./provider.ts";

const ANDROID_PERMISSIONS = [
  PermissionsAndroid.PERMISSIONS.ACCESS_FINE_LOCATION,
  PermissionsAndroid.PERMISSIONS.ACCESS_COARSE_LOCATION,
];

function mapRequestResult(result: string): PermissionState {
  if (result === PermissionsAndroid.RESULTS.GRANTED) return "granted";
  if (result === PermissionsAndroid.RESULTS.NEVER_ASK_AGAIN) return "blocked";
  return "denied";
}

export function createNativeLocationProvider(): LocationProvider {
  return {
    async checkPermission(): Promise<PermissionState> {
      if (Platform.OS !== "android") return "granted";
      try {
        const fine = await PermissionsAndroid.check(ANDROID_PERMISSIONS[0]);
        if (fine) return "granted";
        const coarse = await PermissionsAndroid.check(ANDROID_PERMISSIONS[1]);
        return coarse ? "granted" : "denied";
      } catch {
        return "unavailable";
      }
    },

    async requestPermission(): Promise<PermissionState> {
      if (Platform.OS !== "android") return "granted";
      try {
        const result = await PermissionsAndroid.request(ANDROID_PERMISSIONS[0], {
          title: "Permissão de localização",
          message:
            "O GasFlow usa sua localização para mostrar a rota e acompanhar a entrega durante o seu turno.",
          buttonPositive: "Permitir",
          buttonNegative: "Agora não",
        });
        return mapRequestResult(result);
      } catch {
        return "unavailable";
      }
    },

    async isGpsEnabled(): Promise<GpsState> {
      // Sem módulo nativo de LocationManager não há como saber com certeza.
      return null;
    },

    getCurrent(options?: { timeoutMs?: number }): Promise<LocationFix> {
      return new Promise<LocationFix>((resolve, reject) => {
        Geolocation.getCurrentPosition(
          (position) => {
            resolve({
              latitude: position.coords.latitude,
              longitude: position.coords.longitude,
              accuracy: position.coords.accuracy ?? null,
              timestamp: position.timestamp,
              speed: position.coords.speed ?? null,
              bearing: position.coords.heading ?? null,
            });
          },
          (error) => reject(new Error(error.message || `GPS indisponível (${error.code})`)),
          {
            enableHighAccuracy: true,
            timeout: options?.timeoutMs ?? 15_000,
            maximumAge: 0,
          },
        );
      });
    },
  };
}
