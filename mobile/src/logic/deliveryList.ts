/**
 * deliveryList — classificação e filtro da lista de entregas (módulo PURO).
 *
 * A missão exige que o entregador diferencie, na lista, seis situações:
 * pendente · em andamento · concluída · cancelada · falha · aguardando
 * sincronização. Isso não pode ficar espalhado em `if` dentro de duas telas
 * (Início e Entregas) com regras divergentes — por isso vive aqui, sem React
 * Native, testado em `node --test`.
 *
 * Regras de honestidade:
 * - "aguardando sincronização" NUNCA é inferido do status: é a presença de uma
 *   ação pendente na fila offline para aquela entrega (conjunto vindo do
 *   `PersistentQueueStorage`). Sem ação na fila, não há selo.
 * - status desconhecido (contrato novo do backend) não some da lista: entra em
 *   "todas" e não casa com nenhum filtro específico;
 * - cancelada e falha são situações distintas (desfechos diferentes na
 *   operação), nunca agrupadas.
 */

/** Situações pelas quais a UI filtra. */
export type DeliveryFilter =
  | "all"
  | "waiting"
  | "active"
  | "delivered"
  | "failed"
  | "cancelled"
  | "pendingSync";

/** O mínimo que a lista precisa de uma entrega para classificar. */
export interface ClassifiableDelivery {
  delivery_id: string;
  status: string;
}

/** Ainda não saiu para a rua (espelho dos status "a sair" da rota). */
const WAITING_STATUSES: readonly string[] = ["PENDING", "ASSIGNED", "DISPATCHED"];
/** Em andamento: saiu para a rua. */
const ACTIVE_STATUSES: readonly string[] = ["EN_ROUTE", "ARRIVED"];
const DELIVERED_STATUSES: readonly string[] = ["DELIVERED"];
const FAILED_STATUSES: readonly string[] = ["FAILED"];
const CANCELLED_STATUSES: readonly string[] = ["CANCELLED", "CANCELED"];

export function isWaitingStatus(status: string): boolean {
  return WAITING_STATUSES.includes(status);
}

export function isActiveStatus(status: string): boolean {
  return ACTIVE_STATUSES.includes(status);
}

export function isDeliveredStatus(status: string): boolean {
  return DELIVERED_STATUSES.includes(status);
}

export function isFailedStatus(status: string): boolean {
  return FAILED_STATUSES.includes(status);
}

export function isCancelledStatus(status: string): boolean {
  return CANCELLED_STATUSES.includes(status);
}

/** Situação "aberta" (ainda exige ação do entregador). */
export function isOpenStatus(status: string): boolean {
  return isWaitingStatus(status) || isActiveStatus(status);
}

/** Contadores exibidos nos chips de filtro. */
export interface DeliveryListCounts {
  all: number;
  waiting: number;
  active: number;
  delivered: number;
  failed: number;
  cancelled: number;
  pendingSync: number;
}

/**
 * Uma entrega está "aguardando sincronização" quando existe ação pendente na
 * fila offline para ela. O conjunto é sempre explícito — nada é inferido.
 */
export function isPendingSync(
  deliveryId: string,
  pendingSyncIds: ReadonlySet<string> | readonly string[] | null | undefined,
): boolean {
  if (!pendingSyncIds) return false;
  if (pendingSyncIds instanceof Set) return pendingSyncIds.has(deliveryId);
  return (pendingSyncIds as readonly string[]).includes(deliveryId);
}

/** Verdadeiro quando a entrega casa com o filtro pedido. */
export function matchesFilter(
  delivery: ClassifiableDelivery,
  filter: DeliveryFilter,
  pendingSyncIds?: ReadonlySet<string> | readonly string[] | null,
): boolean {
  switch (filter) {
    case "all":
      return true;
    case "waiting":
      return isWaitingStatus(delivery.status);
    case "active":
      return isActiveStatus(delivery.status);
    case "delivered":
      return isDeliveredStatus(delivery.status);
    case "failed":
      return isFailedStatus(delivery.status);
    case "cancelled":
      return isCancelledStatus(delivery.status);
    case "pendingSync":
      return isPendingSync(delivery.delivery_id, pendingSyncIds);
    default:
      return true;
  }
}

/** Filtra preservando a ordem original da rota (nunca reordena sozinho). */
export function filterDeliveries<T extends ClassifiableDelivery>(
  deliveries: readonly T[],
  filter: DeliveryFilter,
  pendingSyncIds?: ReadonlySet<string> | readonly string[] | null,
): T[] {
  if (filter === "all") return [...deliveries];
  return deliveries.filter((delivery) => matchesFilter(delivery, filter, pendingSyncIds));
}

/** Conta cada situação uma única vez (os chips não se sobrepõem, salvo "todas"). */
export function deliveryListCounts<T extends ClassifiableDelivery>(
  deliveries: readonly T[],
  pendingSyncIds?: ReadonlySet<string> | readonly string[] | null,
): DeliveryListCounts {
  const counts: DeliveryListCounts = {
    all: deliveries.length,
    waiting: 0,
    active: 0,
    delivered: 0,
    failed: 0,
    cancelled: 0,
    pendingSync: 0,
  };

  for (const delivery of deliveries) {
    if (isWaitingStatus(delivery.status)) counts.waiting += 1;
    else if (isActiveStatus(delivery.status)) counts.active += 1;
    else if (isDeliveredStatus(delivery.status)) counts.delivered += 1;
    else if (isFailedStatus(delivery.status)) counts.failed += 1;
    else if (isCancelledStatus(delivery.status)) counts.cancelled += 1;
    if (isPendingSync(delivery.delivery_id, pendingSyncIds)) counts.pendingSync += 1;
  }

  return counts;
}

/** Rótulo curto do filtro (usado nos chips; a ordem é a da UI). */
export const DELIVERY_FILTER_LABELS: Record<DeliveryFilter, string> = {
  all: "Todas",
  waiting: "Pendentes",
  active: "Em andamento",
  delivered: "Concluídas",
  failed: "Falhas",
  cancelled: "Canceladas",
  pendingSync: "Aguardando sync",
};

/** Filtros na ordem em que aparecem na tela. */
export const DELIVERY_FILTER_ORDER: readonly DeliveryFilter[] = [
  "all",
  "waiting",
  "active",
  "delivered",
  "failed",
  "cancelled",
  "pendingSync",
];

/**
 * Busca local na rota (cliente, endereço ou número do pedido).
 *
 * Regras: sem diferenciar maiúsculas/minúsculas ou acentos; todos os termos
 * digitados precisam aparecer em algum dos campos; a ordem original da rota é
 * preservada; consulta vazia devolve uma cópia da lista.
 */
export interface SearchableDelivery extends ClassifiableDelivery {
  customer_name?: string | null;
  address?: string | null;
}

export function normalizeSearchText(value: unknown): string {
  return String(value ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim()
    .replace(/\s+/g, " ");
}

export function matchesDeliverySearch(delivery: SearchableDelivery, query: string): boolean {
  const tokens = normalizeSearchText(query).split(" ").filter(Boolean);
  if (tokens.length === 0) return true;
  const haystack = normalizeSearchText(
    [delivery.delivery_id, delivery.customer_name, delivery.address].filter(Boolean).join(" "),
  );
  return tokens.every((token) => haystack.includes(token));
}

export function searchDeliveries<T extends SearchableDelivery>(
  deliveries: readonly T[],
  query: string,
): T[] {
  if (normalizeSearchText(query).length === 0) return [...deliveries];
  return deliveries.filter((delivery) => matchesDeliverySearch(delivery, query));
}

/**
 * Mantém o filtro selecionado coerente com a lista: se o filtro escolhido ficou
 * vazio, a tela não deve mostrar "nada aqui" como se a rota estivesse vazia —
 * o chamador troca para "all" quando `all > 0` e o filtro zerou.
 */
export function reconcileFilter(
  filter: DeliveryFilter,
  counts: DeliveryListCounts,
): DeliveryFilter {
  if (filter === "all") return "all";
  if (counts[filter] > 0) return filter;
  return counts.all > 0 ? "all" : filter;
}
