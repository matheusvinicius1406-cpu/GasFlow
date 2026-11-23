/**
 * GERADO POR scripts/sync-version.mjs - NAO EDITE A MAO.
 *
 * Fonte unica: mobile/version.json
 */
export const APP_VERSION = {
  versionName: "1.2.2",
  versionCode: 5,
  runtimeVersion: "gasflow-rn076-1",
  releaseChannel: "stable",
  minimumSupportedVersionCode: 4,
  minimumSupportedAndroid: 24,
} as const;

export type AppVersion = typeof APP_VERSION;
