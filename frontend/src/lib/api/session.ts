/**
 * Chaves da sessão (B5) — módulo próprio de propósito.
 *
 * O cliente de API (`client.ts`) é mockado inteiro em vários testes
 * (`vi.mock('@/lib/api/client')`). Constantes que todo o app lê não podem
 * morar lá: quem mocka o módulo passaria a precisar reexportá-las, e um
 * `AuthProvider` montado em teste quebraria sem motivo. Aqui elas são apenas
 * dados, sem dependência de axios.
 */

/** Access JWT curto — vai no header `Authorization` de cada request. */
export const ACCESS_TOKEN_KEY = 'gasflow_token'

/**
 * Refresh opaco e rotativo. **Nunca** vai no header de request do dia a dia:
 * só na chamada de `/auth/refresh`. Deixá-lo vazar é entregar a sessão.
 *
 * As strings são literais (não `import.meta`/prefixo) porque o gate IPC do
 * desktop e o bridge de realtime leem `gasflow_token` direto do localStorage.
 */
export const REFRESH_TOKEN_KEY = 'gasflow_refresh'

/** Emitido quando o access é renovado — o desktop re-registra o token no main. */
export const SESSION_REFRESHED_EVENT = 'gasflow:session-refreshed'

/**
 * Emitido quando o backend recusa uma rota por troca de senha pendente
 * (`403` + `detail: "Password change required"`). O `AuthProvider` ouve e
 * levanta o gate — sem isso um reset em pleno uso viraria um 403 mudo.
 */
export const PASSWORD_CHANGE_REQUIRED_EVENT = 'gasflow:password-change-required'

/**
 * Modo cookie (Onda 1, frente C) — access só em memória, refresh em cookie
 * httpOnly do backend. DESLIGADO por padrão (`VITE_SESSION_COOKIE_MODE=1`
 * liga no build) porque exige o contrato de backend abaixo; com a flag
 * desligada o comportamento é exatamente o de hoje (localStorage), então
 * este patch pode entrar antes do backend sem quebrar a sessão de ninguém.
 *
 * Contrato exigido do backend para ligar a flag (frente B):
 * 1. `POST /auth/login` e `POST /auth/refresh` emitem
 *    `Set-Cookie: gasflow_refresh=<opaco>; HttpOnly; Secure;
 *    SameSite=Lax; Path=/api/auth; Max-Age=<ttl do refresh>`
 *    (Path no caminho VISÍVEL ao navegador: a API é chamada como
 *    `/api/auth/*`; se o deploy mudar o prefixo, o Path muda junto).
 *    Rotação + detecção de reuso atuais preservadas no servidor.
 * 2. `POST /auth/refresh` aceita corpo VAZIO e lê o refresh do cookie
 *    (durante a transição, também aceita `{refresh_token}` legado uma vez
 *    e responde já com o cookie — é o que migra sessões existentes sem
 *    deslogar todo mundo; o frontend apaga as chaves legadas em seguida).
 * 3. Resposta de login/refresh não precisa mais trazer `refresh_token`
 *    no corpo (se trouxer, o frontend em modo cookie descarta).
 * 4. `POST /auth/logout` revoga e limpa o cookie (`Max-Age=0`, mesmo Path).
 * 5. CSRF: refresh/logout são os únicos endpoints autenticados por cookie;
 *    SameSite=Lax + checagem de Origin/Referer no backend (ou double-submit)
 *    — o restante da API continua Bearer, imune a CSRF clássico.
 * 6. Se o painel for cross-origin (Vercel -> API em outro domínio):
 *    CORS com `Access-Control-Allow-Credentials: true` e origem exata
 *    (nunca `*`), cookie `SameSite=None; Secure`. Same-origin dispensa.
 *
 * Dependências fora do backend antes de ligar:
 * - realtime (`lib/realtime.ts` recebe token por query) precisa ler o
 *   access da memória/contexto, não do localStorage;
 * - desktop/Electron: o gate IPC já recebe o token via
 *   `reportSessionToken`, mas qualquer leitura direta de `gasflow_token`
 *   do localStorage no main/preload precisa sair.
 */
export function resolveSessionCookieMode(value: unknown): boolean {
  return value === '1' || value === 'true'
}

export const SESSION_COOKIE_MODE: boolean = resolveSessionCookieMode(
  import.meta.env?.VITE_SESSION_COOKIE_MODE,
)

/** Ponte exposta pelo preload do Desktop (window.gasflow). */
export interface GasflowDesktopBridge {
  desktopSession?: boolean
  getSessionToken?: () => Promise<string | null>
  desktopRefreshSession?: () => Promise<{ ok?: boolean; token?: string }>
  desktopLogout?: () => Promise<unknown>
  reportSessionToken?: (token: string) => Promise<unknown>
  notifySessionChanged?: () => Promise<unknown>
}

export function getDesktopBridge(): GasflowDesktopBridge | null {
  if (typeof window === 'undefined') return null
  const bridge = (window as unknown as { gasflow?: GasflowDesktopBridge }).gasflow
  return bridge ?? null
}

/**
 * Desktop com sessão protegida: o token vive no main process/cofre do SO e
 * nunca é escrito no localStorage do renderer.
 */
export function isDesktopSecureSession(): boolean {
  return getDesktopBridge()?.desktopSession === true
}

/** Access token em memória (nunca persistido em modo cookie/Desktop seguro). */
let accessTokenInMemory: string | null = null

export function getAccessToken(): string | null {
  return accessTokenInMemory
}

export function setAccessToken(token: string | null): void {
  accessTokenInMemory = token
}

/** Remove apenas resíduos legados do localStorage (preserva a memória). */
export function clearLegacySessionStorage(): void {
  try {
    localStorage.removeItem(ACCESS_TOKEN_KEY)
    localStorage.removeItem(REFRESH_TOKEN_KEY)
  } catch {
    // Ambiente sem localStorage (teste/SSR) — nada a limpar.
  }
}

/** Apaga memória + chaves legadas. Seguro chamar em qualquer modo. */
export function clearSessionTokens(): void {
  accessTokenInMemory = null
  clearLegacySessionStorage()
}
