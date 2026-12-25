/**
 * Política de renovação de sessão administrativa no processo principal.
 *
 * Em 401/403 a renovação só é tentada quando:
 * - a resposta foi exatamente 401 (sessão expirada; 403 continua negado);
 * - a credencial não veio de variável de ambiente (fonte escolhida pelo
 *   operador; não misturar cofre e ambiente);
 * - existe refresh token guardado no cofre.
 *
 * Regra pura para ser testável fora do Electron.
 */
export interface RefreshDecisionInput {
  status: number | null
  envTokenPresent: boolean
  hasRefreshToken: boolean
}

export function shouldAttemptSessionRefresh(input: RefreshDecisionInput): boolean {
  if (input.status !== 401) return false
  if (input.envTokenPresent) return false
  return input.hasRefreshToken
}
