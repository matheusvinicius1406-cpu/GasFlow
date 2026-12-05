/**
 * config — alvos de conexão (compatibilidade e overrides de teste).
 *
 * A configuração efetiva do app vive em `endpoints.ts` (fonte única) e o
 * estado observável em `connectionStore.ts`. Este módulo permanece para os
 * testes puros e para overrides pontuais, sem nenhum default de localhost.
 */

import { APP_VERSION } from "../generated/version.ts";

export interface ConnectionConfig {
  lanBaseUrl: string;
  cloudBaseUrl: string;
  relayToken: string;
}

/**
 * Defaults neutros: nada de `10.0.2.2`/`127.0.0.1`. O boot resolve o endpoint
 * público (e o fallback LAN, quando o build define) em `endpoints.ts`.
 */
export const DEFAULT_CONNECTION_CONFIG: ConnectionConfig = {
  lanBaseUrl: "",
  cloudBaseUrl: "",
  relayToken: "",
};

let current: ConnectionConfig = { ...DEFAULT_CONNECTION_CONFIG };

export function setConnectionConfig(config: Partial<ConnectionConfig>): void {
  current = { ...current, ...config };
}

export function getConnectionConfig(): ConnectionConfig {
  return { ...current };
}

/** Formato consumido pelo resolveConnection (connection.ts). */
export function getConnectionTargets(): {
  lan: { baseUrl: string } | null;
  cloud: { baseUrl: string; relayToken: string } | null;
} {
  return {
    lan: current.lanBaseUrl ? { baseUrl: current.lanBaseUrl } : null,
    cloud: current.cloudBaseUrl
      ? { baseUrl: current.cloudBaseUrl, relayToken: current.relayToken }
      : null,
  };
}

/** Reseta overrides (usado entre testes). */
export function resetConnectionConfig(): void {
  current = { ...DEFAULT_CONNECTION_CONFIG };
}

let _appVersion: string = APP_VERSION.versionName;
export function getCurrentAppVersion(): string {
  return _appVersion;
}
export function setAppVersion(version: string): void {
  _appVersion = version;
}
