/**
 * Cofre da sessão do Desktop.
 *
 * O token de sessão do fluxo nativo NÃO fica no localStorage do renderer.
 * Vive em memória no main process e, quando o safeStorage (DPAPI/Keychain)
 * está disponível, é persistido cifrado em `desktop-session.bin` para a
 * restauração explícita (opt-in) no próximo boot.
 */
import * as path from "node:path";

export interface SessionCrypto {
  isAvailable(): boolean;
  encrypt(plain: string): string;
  decrypt(encoded: string): string;
}

export interface SessionIo {
  readText(file: string): string | null;
  writeText(file: string, content: string): void;
  exists(file: string): boolean;
  remove(file: string): void;
}

export interface StoredSession {
  token: string;
  refreshToken: string;
}

export const DESKTOP_SESSION_FILENAME = "desktop-session.bin";

export function desktopSessionPath(userData: string): string {
  return path.join(userData, DESKTOP_SESSION_FILENAME);
}

export function readDesktopSession(
  userData: string,
  crypto: SessionCrypto,
  io: SessionIo,
): StoredSession | null {
  if (!crypto.isAvailable()) return null;
  const file = desktopSessionPath(userData);
  if (!io.exists(file)) return null;
  const raw = io.readText(file);
  if (!raw) return null;
  try {
    const payload = JSON.parse(crypto.decrypt(raw)) as { token?: unknown; refreshToken?: unknown };
    const token = typeof payload.token === "string" ? payload.token : "";
    const refreshToken = typeof payload.refreshToken === "string" ? payload.refreshToken : "";
    if (!token) return null;
    return { token, refreshToken };
  } catch {
    return null;
  }
}

export function writeDesktopSession(
  userData: string,
  session: StoredSession,
  crypto: SessionCrypto,
  io: SessionIo,
): boolean {
  if (!crypto.isAvailable()) return false;
  if (!session.token) return false;
  try {
    const encoded = crypto.encrypt(JSON.stringify({ token: session.token, refreshToken: session.refreshToken || "" }));
    io.writeText(desktopSessionPath(userData), encoded);
    return true;
  } catch {
    return false;
  }
}

export function clearDesktopSession(
  userData: string,
  io: SessionIo,
): void {
  try {
    const file = desktopSessionPath(userData);
    if (io.exists(file)) io.remove(file);
  } catch {
    /* best-effort */
  }
}
