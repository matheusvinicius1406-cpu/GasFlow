/**
 * Histórico de entregas — lógica pura (sem React, sem rede).
 *
 * Regras:
 * - o histórico é somente de estados finais; a rota do dia continua na tela
 *   principal. Se o backend devolver algo fora disso, o app descarta;
 * - mesclar páginas nunca duplica entrega (dedupe por id, preservando ordem);
 * - data ausente/inválida não vira "agora" nem "—" enganoso: é `null`.
 */

import type { DeliveryHistoryDTO } from "./api";

export const HISTORY_STATUSES = ["DELIVERED", "FAILED"] as const;

export interface HistoryItem {
  deliveryId: string;
  customerName: string;
  addressText: string;
  status: string;
  deliveredAt: string | null;
  photoCount: number;
  hasSignature: boolean;
}

export function isHistoryStatus(status: unknown): boolean {
  return typeof status === "string" && (HISTORY_STATUSES as readonly string[]).includes(status);
}

function addressText(address: DeliveryHistoryDTO["address"]): string {
  if (!address) return "";
  const line = [address.street, address.number].filter(Boolean).join(", ");
  const city = [address.neighborhood, address.city].filter(Boolean).join(" · ");
  return [line, city].filter(Boolean).join(" — ");
}

export function toHistoryItem(raw: DeliveryHistoryDTO): HistoryItem | null {
  if (!raw || !raw.id || !isHistoryStatus(raw.status)) return null;
  const deliveredAt =
    typeof raw.delivered_at === "string" && raw.delivered_at.length > 0
      ? raw.delivered_at
      : null;
  return {
    deliveryId: raw.id,
    customerName: raw.customer_name || "Cliente",
    addressText: addressText(raw.address),
    status: raw.status,
    deliveredAt,
    photoCount: Math.max(0, Number(raw.proof?.media_count ?? 0)),
    hasSignature: Boolean(raw.proof?.has_signature),
  };
}

/** Converte a página do backend, descartando itens fora do histórico. */
export function toHistoryItems(page: { deliveries?: DeliveryHistoryDTO[] }): HistoryItem[] {
  const items: HistoryItem[] = [];
  for (const raw of page.deliveries ?? []) {
    const item = toHistoryItem(raw);
    if (item) items.push(item);
  }
  return items;
}

/** Mescla páginas sem duplicar, preservando a ordem recebida. */
export function mergeHistoryPages(
  current: HistoryItem[],
  incoming: HistoryItem[],
): HistoryItem[] {
  const seen = new Set(current.map((item) => item.deliveryId));
  const merged = [...current];
  for (const item of incoming) {
    if (seen.has(item.deliveryId)) continue;
    seen.add(item.deliveryId);
    merged.push(item);
  }
  return merged;
}

export function historyStatusLabel(status: string): string {
  if (status === "DELIVERED") return "Entregue";
  if (status === "FAILED") return "Falhou";
  return status;
}

/**
 * Data local curta. `null` quando o timestamp é inválido — a UI mostra
 * "data não registrada", sem inventar horário.
 */
export function formatHistoryDate(iso: string | null, timeZone?: string): string | null {
  if (!iso) return null;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return null;
  try {
    return new Intl.DateTimeFormat("pt-BR", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      timeZone,
    }).format(parsed);
  } catch {
    return parsed.toISOString().slice(0, 16).replace("T", " ");
  }
}

export function historySummary(items: HistoryItem[]): { delivered: number; failed: number } {
  let delivered = 0;
  let failed = 0;
  for (const item of items) {
    if (item.status === "DELIVERED") delivered += 1;
    else if (item.status === "FAILED") failed += 1;
  }
  return { delivered, failed };
}
