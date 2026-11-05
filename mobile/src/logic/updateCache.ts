/**
 * updateCache — último manifesto válido e dispensa de atualização opcional.
 *
 * O storage é injetado (`ManifestStorage`) para o módulo continuar puro e
 * testável; o app passa AsyncStorage. O cache só é lido DEPOIS de revalidado
 * pelo `parseUpdateManifest` — cache não é fonte de confiança.
 */

import type { UpdateChannel, UpdateManifest } from "./updateManifest.ts";

export interface ManifestStorage {
  getItem(key: string): Promise<string | null>;
  setItem(key: string, value: string): Promise<void>;
  removeItem?(key: string): Promise<void>;
}

export const MANIFEST_CACHE_KEY = "gasflow.mobile.update.manifest.v1";
export const DISMISSED_KEY_PREFIX = "gasflow.mobile.update.dismissed.";

export function manifestCacheKey(channel: UpdateChannel): string {
  return `${MANIFEST_CACHE_KEY}.${channel}`;
}

export function dismissedKey(versionCode: number): string {
  return `${DISMISSED_KEY_PREFIX}${versionCode}`;
}

/** Lê o segundo campo do cache; devolve `null` para JSON inválido/ausente. */
export async function readCachedManifest(
  storage: ManifestStorage,
  channel: UpdateChannel,
): Promise<unknown | null> {
  try {
    const raw = await storage.getItem(manifestCacheKey(channel));
    if (!raw) return null;
    return JSON.parse(raw) as unknown;
  } catch {
    return null;
  }
}

export async function writeCachedManifest(
  storage: ManifestStorage,
  manifest: UpdateManifest,
): Promise<void> {
  try {
    await storage.setItem(manifestCacheKey(manifest.channel), JSON.stringify(manifest));
  } catch {
    // Cache é otimização: falha de disco não pode impedir a atualização.
  }
}

export async function isUpdateDismissed(
  storage: ManifestStorage,
  versionCode: number,
): Promise<boolean> {
  try {
    return (await storage.getItem(dismissedKey(versionCode))) === "1";
  } catch {
    return false;
  }
}

export async function dismissUpdate(
  storage: ManifestStorage,
  versionCode: number,
): Promise<void> {
  try {
    await storage.setItem(dismissedKey(versionCode), "1");
  } catch {
    // idem: dispensa é conveniência
  }
}

export async function clearDismissed(
  storage: ManifestStorage,
  versionCode: number,
): Promise<void> {
  try {
    await storage.removeItem?.(dismissedKey(versionCode));
  } catch {
    // no-op
  }
}
