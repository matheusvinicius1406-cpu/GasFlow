/**
 * refreshStorage — custódia do refresh token fora do AsyncStorage.
 *
 * Fica em um serviço PRÓPRIO do Keychain (`gasflow.driver.refresh`), separado
 * do access token (`gasflow.driver.session`). Motivos:
 * - o access token continua funcionando sozinho se o refresh for apagado;
 * - o logout rotaciona/limpa os dois de forma independente;
 * - não quebra o formato persistido por versões anteriores do app.
 *
 * Em produção o adapter é o `react-native-keychain` (EncryptedSharedPreferences
 * no Android). Memória é o fallback de teste/dev.
 *
 * Módulo puro — nenhum import de React Native.
 */

import type { KeychainLike } from "./tokenStorage.ts";

export interface RefreshTokenStorage {
  get(): Promise<string | null>;
  set(token: string): Promise<void>;
  clear(): Promise<void>;
}

export function createMemoryRefreshStorage(): RefreshTokenStorage {
  let value: string | null = null;
  return {
    async get() {
      return value;
    },
    async set(token: string) {
      value = token;
    },
    async clear() {
      value = null;
    },
  };
}

const KEYCHAIN_SERVICE = "gasflow.driver.refresh";
const KEYCHAIN_USER = "driver";

/** Refresh token no Keystore do Android. Produção. */
export function createKeychainRefreshStorage(keychain: KeychainLike): RefreshTokenStorage {
  return {
    async get() {
      const entry = await keychain.getGenericPassword({ service: KEYCHAIN_SERVICE }).catch(() => false);
      return entry && typeof entry === "object" ? (entry.password ?? null) : null;
    },
    async set(token: string) {
      await keychain.setGenericPassword(KEYCHAIN_USER, token, { service: KEYCHAIN_SERVICE });
    },
    async clear() {
      await keychain.resetGenericPassword({ service: KEYCHAIN_SERVICE }).catch(() => undefined);
    },
  };
}

let current: RefreshTokenStorage = createMemoryRefreshStorage();

/** Injeta o storage efetivo (Keychain em produção). Chamar no boot. */
export function setRefreshTokenStorage(storage: RefreshTokenStorage): void {
  current = storage;
}

export function getRefreshTokenStorage(): RefreshTokenStorage {
  return current;
}
