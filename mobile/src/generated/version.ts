/**
 * GERADO POR scripts/sync-version.mjs - NAO EDITE A MAO.
 *
 * Fonte unica: mobile/version.json
 */
export const APP_VERSION = {
  versionName: "1.4.1",
  versionCode: 11,
  runtimeVersion: "gasflow-rn076-1",
  releaseChannel: "stable",
  minimumSupportedVersionCode: 4,
  minimumSupportedVersionName: "1.2.1",
  minimumSupportedAndroid: 24,
  /**
   * Fallback LAN opcional, definido no version.json do build. Vazio em builds
   * de producao; usado apenas quando o endpoint publico estiver indisponivel.
   */
  lanFallbackBaseUrl: "",
  publicBaseUrl: "https://gasflow-server.shares.zrok.io",
} as const;

export type AppVersion = typeof APP_VERSION;
