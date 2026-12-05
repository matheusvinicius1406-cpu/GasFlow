/**
 * async — utilidades de tempo para o boot nunca ficar travado.
 *
 * Regra de produto: nenhuma etapa de inicialização pode bloquear a UI para
 * sempre. Se o Keychain, o storage ou a rede não responderem, o app abre em
 * modo degradado (offline) em vez de ficar na splash.
 */

export function withTimeout<T>(promise: Promise<T>, ms: number, fallback: T): Promise<T> {
  return new Promise<T>((resolve) => {
    let settled = false;
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      resolve(fallback);
    }, ms);

    promise.then(
      (value) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        resolve(value);
      },
      () => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        resolve(fallback);
      },
    );
  });
}

/** Executa uma etapa opcional sem propagar erro (boot resiliente). */
export async function safeStep(step: () => Promise<unknown>, ms: number): Promise<boolean> {
  return withTimeout(
    step().then(
      () => true,
      () => false,
    ),
    ms,
    false,
  );
}
