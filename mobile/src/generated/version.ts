/**
 * GERADO POR scripts/sync-version.mjs - NAO EDITE A MAO.
 *
 * Fonte unica: mobile/version.json
 */
export const APP_VERSION = {
  versionName: "1.2.3",
  versionCode: 6,
  runtimeVersion: "gasflow-rn076-1",
  releaseChannel: "stable",
  minimumSupportedVersionCode: 4,
  minimumSupportedVersionName: "1.2.1",
  minimumSupportedAndroid: 24,
  /**
   * Fallback LAN opcional, definido no version.json do build. Vazio em builds
   * de producao; usado apenas quando o endpoint publico estiver indisponivel.
   */
  lanFallbackBaseUrl: "http://192.168.0.190:8000",
} as const;

export type AppVersion = typeof APP_VERSION;
