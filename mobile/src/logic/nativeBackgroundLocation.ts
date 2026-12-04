/**
 * Ponte opcional para o módulo nativo de localização em segundo plano.
 *
 * O módulo Kotlin (`mobile/native/background-location/`) ainda NÃO está
 * integrado ao build — este adaptador existe para que a integração futura não
 * toque na lógica de rastreamento: ele detecta o módulo, expõe capacidades e
 * degrada para "indisponível" sem lançar exceção.
 *
 * Regras:
 * - ausência do módulo NUNCA quebra o app (build atual continua em 1º plano);
 * - `start` só deve ser chamado com ação autorizada do entregador e rota ativa;
 * - nunca há rastreamento oculto: o serviço nativo mostra notificação.
 */

export interface NativeBackgroundLocationModule {
  isAvailable?: () => Promise<boolean> | boolean;
  start?: (options: Record<string, unknown>) => Promise<boolean> | boolean;
  stop?: () => Promise<boolean> | boolean;
  getStatus?: () => Promise<{ running?: boolean }> | { running?: boolean };
}

export interface BackgroundLocationAdapter {
  available: boolean;
  start: (options?: Record<string, unknown>) => Promise<boolean>;
  stop: () => Promise<boolean>;
  isRunning: () => Promise<boolean>;
}

function noopAdapter(): BackgroundLocationAdapter {
  return {
    available: false,
    start: async () => false,
    stop: async () => false,
    isRunning: async () => false,
  };
}

/** Resolve o adaptador a partir do objeto de módulos nativos (injetável em teste). */
export function resolveBackgroundLocation(
  modules: Record<string, unknown> | null | undefined,
): BackgroundLocationAdapter {
  const candidate = modules?.GasFlowBackgroundLocation as
    | NativeBackgroundLocationModule
    | undefined;
  if (!candidate || typeof candidate !== "object") return noopAdapter();
  if (typeof candidate.start !== "function" || typeof candidate.stop !== "function") {
    return noopAdapter();
  }
  return {
    available: true,
    start: async (options = {}) => {
      try {
        return Boolean(await candidate.start?.(options));
      } catch {
        return false;
      }
    },
    stop: async () => {
      try {
        return Boolean(await candidate.stop?.());
      } catch {
        return false;
      }
    },
    isRunning: async () => {
      try {
        const status = await candidate.getStatus?.();
        return Boolean(status?.running);
      } catch {
        return false;
      }
    },
  };
}
