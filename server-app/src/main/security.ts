/**
 * Política única de TLS do processo principal.
 *
 * `rejectUnauthorized: true` valida cadeia e hostname em toda requisição
 * HTTPS. Não existe configuração, variável de ambiente ou argumento capaz de
 * alterar este valor. Confiar na CA interna do Caddy é uma etapa futura e
 * deverá acrescentar uma CA confiável, nunca desligar a verificação.
 */
export const STRICT_TLS_OPTIONS = Object.freeze({
  rejectUnauthorized: true as const,
})

/**
 * Nesta fase o renderer não precisa de câmera, microfone, geolocalização,
 * notificações nem qualquer outra permissão. O padrão é negar.
 */
export const DENY_RENDERER_PERMISSION = false as const
