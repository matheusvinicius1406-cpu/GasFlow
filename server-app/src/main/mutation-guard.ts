/**
 * Serialização + cooldown para ações mutáveis do processo principal.
 *
 * Não é um substituto de RBAC do backend: é uma trava local contra cliques
 * duplicados/replay acidental e rajadas no IPC. Cada ação tem seu próprio
 * lock (uma execução por vez) e intervalo mínimo entre execuções bem-sucedidas.
 */
export type GuardResult<T> =
  | { ok: true; value: T }
  | { ok: false; error: string; retryAfterMs: number }

export class MutationGuard {
  private readonly inFlight = new Set<string>()
  private readonly lastFinishedAt = new Map<string, number>()
  private readonly cooldownMs: number
  private readonly now: () => number

  constructor(cooldownMs = 1000, now: () => number = () => Date.now()) {
    this.cooldownMs = Math.max(0, cooldownMs)
    this.now = now
  }

  async run<T>(action: string, operation: () => Promise<T> | T): Promise<GuardResult<T>> {
    if (this.inFlight.has(action)) {
      return {
        ok: false,
        error: 'Ação já está em andamento. Aguarde a conclusão.',
        retryAfterMs: 0,
      }
    }
    const last = this.lastFinishedAt.get(action)
    const current = this.now()
    if (last !== undefined && current - last < this.cooldownMs) {
      const retryAfterMs = Math.max(0, this.cooldownMs - (current - last))
      return {
        ok: false,
        error: 'Aguarde alguns instantes antes de repetir esta ação.',
        retryAfterMs,
      }
    }
    this.inFlight.add(action)
    try {
      const value = await operation()
      return { ok: true, value }
    } finally {
      this.inFlight.delete(action)
      this.lastFinishedAt.set(action, this.now())
    }
  }
}

/**
 * Limite de tempo para uma operação assíncrona de IPC. Rejeita com mensagem
 * fixa (nunca propaga detalhes internos) e limpa o timer ao concluir.
 */
export async function withTimeout<T>(
  operation: Promise<T> | (() => Promise<T>),
  timeoutMs: number,
  message = 'Tempo esgotado para concluir a ação.',
): Promise<T> {
  const promise = typeof operation === 'function' ? operation() : operation
  let timer: ReturnType<typeof setTimeout> | undefined
  try {
    return await Promise.race([
      promise,
      new Promise<never>((_resolve, reject) => {
        timer = setTimeout(() => reject(new Error(message)), Math.max(1, timeoutMs))
      }),
    ])
  } finally {
    if (timer !== undefined) clearTimeout(timer)
  }
}
