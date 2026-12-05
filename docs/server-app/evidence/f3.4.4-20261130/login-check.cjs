/**
 * Verificação sanitizada do login administrativo (F3.4.4).
 *
 * Lê usuário e senha de variáveis de ambiente, chama POST /api/auth/login do
 * Home Server e imprime SOMENTE campos não sensíveis: status HTTP, success,
 * role, tenant, expires_in e presença (booleana) dos tokens. Nenhum token,
 * senha ou header é impresso ou gravado.
 */
const baseUrl = process.env.GASFLOW_EVIDENCE_BASE_URL || 'http://127.0.0.1:8088'
const username = process.env.GASFLOW_EVIDENCE_ADMIN_USER
const password = process.env.GASFLOW_EVIDENCE_ADMIN_PASSWORD

async function main() {
  if (!username || !password) {
    console.error('credenciais de evidência ausentes')
    process.exit(2)
  }

  const response = await fetch(`${baseUrl}/api/auth/login`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', accept: 'application/json' },
    body: JSON.stringify({ username, password }),
  })

  let body = null
  try {
    body = await response.json()
  } catch {
    body = null
  }

  const safe = body && typeof body === 'object' ? body : {}
  console.log(
    JSON.stringify({
      http_status: response.status,
      success: safe.success ?? null,
      role: safe.role ?? null,
      tenant_id: safe.tenant_id ?? null,
      expires_in: safe.expires_in ?? null,
      has_token: typeof safe.token === 'string' && safe.token.length > 0,
      has_access_token: typeof safe.access_token === 'string' && safe.access_token.length > 0,
      has_refresh_token: typeof safe.refresh_token === 'string' && safe.refresh_token.length > 0,
      error: typeof safe.error === 'string' ? safe.error : null,
    }),
  )

  process.exitCode = response.ok ? 0 : 1
}

main().catch((error) => {
  console.error('falha:', error instanceof Error ? error.message : 'erro')
  process.exitCode = 3
})
