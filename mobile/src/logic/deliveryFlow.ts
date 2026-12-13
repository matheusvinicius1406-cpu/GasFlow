/**
 * deliveryFlow — mapa de ações do entregador espelhando o contrato real do
 * backend (driver_api.py: can_* e os handlers handle_*_delivery).
 *
 * Motivo: a tela e o contêiner wired calculavam `disabled`/status otimista com
 * ifs espalhados, e o `/arrive` (EN_ROUTE → ARRIVED) não existia no app — o
 * backend recusa `complete` fora de ARRIVED, então o entregador não conseguia
 * concluir nada. Este módulo puro concentra as regras e é testado com
 * node --test (sem React Native).
 *
 * Cadeia canônica do domínio:
 *   ASSIGNED/DISPATCHED --start--> EN_ROUTE --arrive--> ARRIVED --complete--> DELIVERED
 */

/** Ações que mudam o status da entrega (o `accept` é tratado pela rota da rota). */
export type DeliveryFlowAction = "start" | "arrive" | "complete" | "fail";

/**
 * Etapas exibidas na linha do tempo do detalhe.
 *
 * `PENDING` NÃO pertence à etapa "Entrega atribuída": o pedido existe, mas
 * ainda não foi atribuído a este motorista. Marcá-lo como etapa ativa fazia
 * uma entrega pendente parecer já atribuída (achado da homologação 1.2.4).
 */
export type DeliveryStepKey = "assigned" | "en_route" | "arrived" | "delivered";

export const DELIVERY_STEPS: ReadonlyArray<{
  key: DeliveryStepKey;
  label: string;
  statuses: readonly string[];
}> = [
  { key: "assigned", label: "Entrega atribuída", statuses: ["ASSIGNED", "DISPATCHED"] },
  { key: "en_route", label: "A caminho do cliente", statuses: ["EN_ROUTE"] },
  { key: "arrived", label: "Chegou ao endereço", statuses: ["ARRIVED"] },
  { key: "delivered", label: "Entrega confirmada", statuses: ["DELIVERED"] },
];

/** Índice da etapa atual; -1 para PENDING e FAILED (fora da cadeia ativa). */
export function currentStepIndex(status: string): number {
  return DELIVERY_STEPS.findIndex((step) => step.statuses.includes(status));
}

/** Estado visual de cada etapa: concluída, atual ou futura. */
export function stepState(
  index: number,
  currentIndex: number,
  failed: boolean,
): "done" | "current" | "todo" {
  if (failed) return index === 0 ? "done" : "todo";
  if (currentIndex < 0) return "todo";
  if (index < currentIndex) return "done";
  if (index === currentIndex) return "current";
  return "todo";
}

/** Status atual → ações que o backend aceita (espelho de driver_api.can_*). */
const ENABLED_FROM: Record<DeliveryFlowAction, readonly string[]> = {
  start: ["ASSIGNED", "DISPATCHED"],
  arrive: ["EN_ROUTE"],
  complete: ["ARRIVED"],
  fail: ["EN_ROUTE", "ARRIVED"],
};

/** Status resultante de cada ação (espelho dos handlers handle_*_delivery). */
const NEXT_STATUS: Record<DeliveryFlowAction, string> = {
  start: "EN_ROUTE",
  arrive: "ARRIVED",
  complete: "DELIVERED",
  fail: "FAILED",
};

/** Ação habilitada para o status atual — mesma regra de validação do servidor. */
export function isActionEnabled(status: string, action: DeliveryFlowAction): boolean {
  return ENABLED_FROM[action].includes(status);
}

/**
 * Status otimista depois da ação. `fail` é tratado pela tela (mantém o status
 * e mostra o motivo), por isso devolve o status atual — nunca inventa estado.
 */
export function nextStatusAfter(status: string, action: DeliveryFlowAction): string {
  if (action === "fail") return status;
  return NEXT_STATUS[action];
}

/** Ações habilitadas para um status (para testes/telemetria de UI). */
export function enabledActions(status: string): DeliveryFlowAction[] {
  return (Object.keys(ENABLED_FROM) as DeliveryFlowAction[]).filter((action) => isActionEnabled(status, action));
}

/**
 * Motivos de falha aceitos pelo backend — espelho exato de
 * `DeliveryFailureReason` (backend/app/domain/delivery/delivery.py).
 *
 * O contrato HTTP espera o campo `failure_reason` com um destes valores. Enviar
 * um valor fora da lista faz o backend cair em `OTHER` silenciosamente, então a
 * UI só oferece opções válidas e o teste garante a paridade com o enum.
 */
export const FAILURE_REASONS = [
  { value: "CUSTOMER_ABSENT", label: "Cliente ausente" },
  { value: "ADDRESS_INVALID", label: "Endereço incorreto" },
  { value: "REFUSED", label: "Cliente recusou" },
  { value: "DAMAGED", label: "Produto avariado" },
  { value: "VEHICLE_FAILURE", label: "Problema no veículo" },
  { value: "WEATHER", label: "Clima impediu" },
  { value: "OTHER", label: "Outro motivo" },
] as const;

export type FailureReason = (typeof FAILURE_REASONS)[number]["value"];

/** Normaliza um motivo vindo da UI; qualquer coisa desconhecida vira `OTHER`. */
export function normalizeFailureReason(value: unknown): FailureReason {
  const found = FAILURE_REASONS.find((r) => r.value === value);
  return found ? found.value : "OTHER";
}
