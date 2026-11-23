/**
 * availability — estado de disponibilidade do entregador.
 *
 * Espelha o contrato do backend (`POST /driver/availability`):
 *   AVAILABLE · PAUSED · UNAVAILABLE
 *
 * O app nunca inventa um quarto estado: "sem conexão" é um estado de conexão
 * (logic/connection.ts), não de disponibilidade. Um dispositivo que perdeu
 * contato continua com o último estado confirmado pelo servidor — mostrar
 * "pausado" por causa de rede seria uma mentira sobre a operação.
 */

export type DriverAvailability = "AVAILABLE" | "PAUSED" | "UNAVAILABLE";

const VALID: readonly DriverAvailability[] = ["AVAILABLE", "PAUSED", "UNAVAILABLE"];

/** Normaliza o `status` do `/driver/me` (que pode vir nulo ou legado). */
export function normalizeAvailability(status: string | null | undefined): DriverAvailability {
  const upper = (status ?? "").trim().toUpperCase();
  return (VALID as readonly string[]).includes(upper)
    ? (upper as DriverAvailability)
    : "AVAILABLE";
}

/** O que o botão faz: pausar quando está disponível; voltar quando pausado. */
export function nextAvailability(current: DriverAvailability): DriverAvailability {
  return current === "PAUSED" ? "AVAILABLE" : "PAUSED";
}

export function isPaused(availability: DriverAvailability): boolean {
  return availability === "PAUSED";
}

export function availabilityLabel(availability: DriverAvailability): string {
  switch (availability) {
    case "PAUSED":
      return "Pausado";
    case "UNAVAILABLE":
      return "Indisponível";
    default:
      return "Disponível";
  }
}

/** Texto da ação de toggle, coerente com o estado atual. */
export function availabilityActionLabel(availability: DriverAvailability): string {
  return availability === "PAUSED" ? "Ficar disponível" : "Pausar";
}
