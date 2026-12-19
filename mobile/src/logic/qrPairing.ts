/**
 * qrPairing — protocolo de vinculação do entregador por QR Code (D2).
 *
 * O QR gerado pelo painel administrativo tem o formato:
 *
 *   GASFLOW_DRIVER_PAIR_V1:<challenge_id>:<segredo de 64 hex>
 *
 * Este módulo é **puro** (fetch injetado, sem RN) para rodar em `node --test`.
 * A leitura óptica em si é responsabilidade de um adapter de câmera; a tela
 * entrega o texto lido para `consumeQrChallenge`, que valida o formato antes
 * de qualquer chamada de rede.
 *
 * Regras de segurança do contrato:
 *  - o app nunca escolhe tenant/entregador: quem resolve é o backend;
 *  - o segredo vai uma única vez no corpo do POST e não é persistido;
 *  - qualquer rejeição do backend vira a MESMA mensagem genérica.
 */

export const QR_PAYLOAD_PREFIX = "GASFLOW_DRIVER_PAIR_V1";
export const QR_SECRET_HEX_LENGTH = 64;
export const MAX_DEVICE_NAME = 200;
export const MAX_INSTALLATION_ID = 100;

export interface PairingPayload {
  challengeId: string;
  secret: string;
}

export interface PairingSession {
  access_token: string;
  refresh_token: string;
  /** Compat: backends antigos devolvem só `token` (opaco). */
  token?: string;
  role: string;
  tenant_id: string;
  expires_at?: string | null;
  /** Credencial assinada do relay (Onda 2) — aditiva, pode vir ausente. */
  relay_driver_token?: string;
  user: {
    id: string;
    username: string;
    display_name?: string;
    driver_id?: string | null;
    must_change_password?: boolean;
  };
}

export type PairingErrorCode = "invalid_payload" | "rejected";

export class PairingError extends Error {
  readonly code: PairingErrorCode;

  constructor(code: PairingErrorCode, message: string) {
    super(message);
    this.name = "PairingError";
    this.code = code;
  }
}

/** Valida e decompõe o texto lido do QR. `null` = formato inválido. */
export function parsePairingPayload(raw: string): PairingPayload | null {
  if (typeof raw !== "string") return null;
  const text = raw.trim();
  if (!text || text.length > 200) return null;

  const parts = text.split(":");
  if (parts.length !== 3) return null;

  const [prefix, challengeId, secret] = parts;
  if (prefix !== QR_PAYLOAD_PREFIX) return null;
  if (!challengeId || challengeId.length > 64) return null;
  if (secret.length !== QR_SECRET_HEX_LENGTH) return null;
  if (!/^[0-9a-f]+$/.test(secret)) return null;

  return { challengeId, secret };
}

function clamp(value: string, max: number): string {
  return (value ?? "").trim().slice(0, max);
}

/**
 * Consome o desafio e devolve a sessão do entregador.
 *
 * @throws PairingError `invalid_payload` (sem rede) ou `rejected` (backend).
 */
export async function consumeQrChallenge(
  fetchFn: typeof fetch,
  baseUrl: string,
  rawPayload: string,
  deviceName: string,
  appInstallationId: string,
): Promise<PairingSession> {
  if (!parsePairingPayload(rawPayload)) {
    throw new PairingError("invalid_payload", "QR Code inválido ou expirado");
  }

  const url = `${baseUrl.replace(/\/+$/, "")}/auth/challenge/consume`;
  let res: Response;
  try {
    res = await fetchFn(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        qr_payload: rawPayload.trim(),
        device_name: clamp(deviceName, MAX_DEVICE_NAME),
        app_installation_id: clamp(appInstallationId, MAX_INSTALLATION_ID),
      }),
    });
  } catch {
    throw new PairingError("rejected", "Não foi possível conectar ao servidor");
  }

  if (!res.ok) {
    // 401/403/429/5xx: mesma resposta para o usuário, sem oráculo de estado.
    throw new PairingError("rejected", "QR Code inválido ou expirado");
  }

  const body = (await res.json()) as PairingSession;
  if (!body?.access_token || !body?.refresh_token) {
    throw new PairingError("rejected", "QR Code inválido ou expirado");
  }
  return body;
}
