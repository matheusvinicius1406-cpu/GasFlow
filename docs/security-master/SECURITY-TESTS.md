# MATRIZ E EVIDÊNCIAS DE TESTES — GASFLOW SECURITY MASTER

**Data:** 30/12/2026 · **Ambiente:** Windows 11, backend `C:\Dev\GasFlow\backend`,
venv de testes `backend\.venv-ci`, banco SQLite descartável criado pelo
`conftest.py` (nunca o banco de produção). Fixtures sintéticas; nenhum dado real
de cliente, áudio real ou segredo real foi usado.
**Limite:** esta matriz registra o que foi executado nesta missão; não é
declaração de cobertura total nem de segurança absoluta.

## 1. Testes de regressão criados

Arquivo: `backend/tests/test_security_master_regressions.py` (11 testes).

| Teste | Achado coberto | O que valida |
|---|---|---|
| `test_spa_file_rejects_sibling_prefix_escape` | GFS-SEC-001 | `_resolve_spa_file` serve arquivo dentro de `dist`, rejeita `../dist-backup/secret.txt` (irmão com prefixo igual) e caminho vazio. |
| `test_security_headers_include_permissions_policy` | GFS-SEC-007 | Header `Permissions-Policy` presente com câmera/pagamento/USB bloqueados e microfone/geolocalização restritos a self; headers de segurança básicos mantidos. |
| `test_voice_verify_token_propagates_real_permissions` | GFS-SEC-002 | `_verify_token` propaga `frozenset` de permissões reais; `_has_ai_use` aceita `ai.use`/`admin.*` e nega `order.read`. |
| `test_voice_ws_rejects_user_without_ai_use` | GFS-SEC-002 | WebSocket de voz fecha com código 4003 antes do `accept` para usuário sem `ai.use`. |
| `test_voice_ws_rejects_invalid_language` | GFS-SEC-002 | `language` fora do padrão é rejeitado com close 4008. |
| `test_voice_ws_enforces_message_and_audio_limits` | GFS-SEC-002 | Mensagem acima de `MAX_WS_MESSAGE_CHARS` e áudio acima de `MAX_AUDIO_BYTES` retornam erro tipado e close 1009; mime com CRLF é rejeitado (`INVALID_MIME_TYPE`). |
| `test_create_user_rejects_weak_password` | GFS-SEC-003 | `POST /auth/users` com senha de 6 chars, só letras ou só dígitos retorna 422. |
| `test_audit_endpoints_bound_limit` | GFS-SEC-004/005 | `/auth/audit` e `/ai/audit` rejeitam `limit=100000` e `limit=0` (422), aceitam limite válido; `/ai/audit` sem token retorna 401. |
| `test_ai_audit_forbidden_for_role_without_ai_use` | GFS-SEC-005 | Usuário DRIVER autenticado recebe 403 em `GET /ai/audit`. |
| `test_outbound_url_validation_and_private_block` | GFS-SEC-006 | Rejeita `file://`, userinfo, `ftp://`; bloqueia loopback e `169.254.169.254` sem opt-in; permite loopback apenas com `allow_private=True`. |
| `test_integration_schema_rejects_non_http_base_url` | GFS-SEC-006 | Schemas de criação/edição rejeitam `file://`, userinfo e `gopher://`; URL https bem formada é aceita. |

## 2. Comandos e resultados exatos

Executados a partir de `C:\Dev\GasFlow\backend` com
`$env:PYTHONIOENCODING='utf-8'`:

| # | Comando (resumo) | Resultado |
|---|---|---|
| 1 | `.\.venv-ci\Scripts\python.exe -m pytest tests\test_security_master_regressions.py -q --timeout=120` (execução final após sanitização das fixtures) | **11 passed in 16.79s** (execução anterior: 18.14s) |
| 2 | `.\.venv-ci\Scripts\python.exe -m pytest tests\test_security_master_regressions.py tests\test_integrations.py tests\test_ai.py tests\test_ai_security_fixes.py tests\test_ai_provider.py tests\test_voice_call_session.py tests\test_voice_realtime_integration.py tests\test_app_integrity.py tests\test_auth_middleware.py tests\test_auth_negative_matrix.py tests\test_roles_catalog_consistency.py tests\test_cross_tenant_isolation.py tests\test_sec01b_admin_security_closure.py tests\test_sec01c_tenants_platform_scope.py tests\test_security.py -q --timeout=90` (execução final) | **336 passed in 129.50s (0:02:09)** (execução anterior: 97.57s) |
| 3 | `.\.venv-ci\Scripts\python.exe -m pytest tests\test_integration_agent_credentials.py -q --timeout=90` (isolado) | **8 passed in 6.75s** |
| 3b | `.\.venv-ci\Scripts\python.exe -m pytest tests\test_integrations.py tests\test_integration_agent_credentials.py -q` (31/12/2026, após limpeza da integração cifrada em `test_integrations.py`) | **40 passed in 69.93s** junto com `test_whatsapp_cloud_webhook_api.py` (40 = 13 webhook + 19 integrações + 8 agente); isolamento GFS-SEC-017 corrigido. |
| 3c | `.\.venv-ci\Scripts\python.exe -m pytest tests\test_whatsapp_cloud_webhook_api.py -q` (31/12/2026) | **13 passed in 4.90s** (inclui 413 para corpo > 256 KiB e rotação de segredo/verify token sem reload). |
| 3d | `.\.venv-ci\Scripts\python.exe -m pytest tests\test_company_context_fail_closed.py -q` (31/12/2026) | **7 passed in 12.87s** (timeout não reproduzido isoladamente). |
| 5 | `.\.venv-ci\Scripts\python.exe -m ruff check app tests` | **All checks passed!** |
| 6 | `.\.venv-ci\Scripts\python.exe -m mypy app` | **Success: no issues found in 439 source files** |
| 7 | `quick_scan.py C:\Dev\GasFlow` (antes/depois) | Antes: 386 candidatos em 11.554 arquivos (1.485 ignorados). Correções iniciais: 389 em 11.556. **Execução final: 385 candidatos em 11.566 arquivos (1.485 ignorados)**. Nenhum candidato novo em `docs/security-master/`, novos testes, `outbound_url.py` ou `voice_call_ws.py`; restantes são `.env` local ignorado, fixtures/testes sintéticos preexistentes, `.venv-ci` e scripts/docs antigos. Nenhum segredo real em arquivo rastreado. |
| 8 | `git check-ignore -v SECURITY-PROFILE.md` / `.env` / `backend/.env` | `.gitignore:155:/SECURITY-PROFILE.md`; `.gitignore:14:.env`. `docs/security-master/` não está ignorado (novos arquivos para revisão do proprietário). |
| 9 | `git ls-files SECURITY-PROFILE.md docs/security-master` | Vazio (perfil ignorado; docs novos não commitados nesta missão). |

> O `quick_scan.py` é heurístico e não substitui gitleaks/Semgrep/SCA; o próprio
> script avisa que histórico Git e lógica de negócio não foram verificados.

## 3. Matriz negativa por superfície

| Superfície | Caso negativo | Evidência/resultado |
|---|---|---|
| SPA fallback | caminho `../dist-backup/secret.txt` ou `..\dist-backup\secret.txt` | Rejeitado (`None`) no teste de regressão; não retorna conteúdo do irmão. |
| WebSocket de voz | token inválido/ausente | `_verify_token` retorna `None`; endpoint fecha 4003 antes do accept. |
| WebSocket de voz | usuário autenticado sem `ai.use` (ex.: DRIVER) | Close 4003; permissões não são mais fabricadas. |
| WebSocket de voz | `must_change_password=true` | Close 4003 (bloqueio de sessão com troca pendente). |
| WebSocket de voz | `language` inválido com quebra de linha | Close 4008. |
| WebSocket de voz | mensagem/base64/áudio acima dos limites | Erro `MESSAGE_TOO_LARGE`/`AUDIO_TOO_LARGE` e close 1009; base64 inválido e mime inválido são rejeitados sem processar turno. |
| Criação de usuário | senha curta ou sem letra/dígito | 422 no schema; conta não é criada. |
| Auditoria | `limit` gigante, zero ou negativo | 422 por constraint `ge=1, le=500`. |
| Auditoria de IA | papel sem `ai.use` | 403. |
| Integrações | `base_url` não HTTP, com userinfo ou host interno | 422 no schema; `test_connection` bloqueia destino privado/loopback/link-local e redirects são validados. |
| Upload de provas | arquivo acima do limite / tipo inválido / path traversal | Revisão de código confirmou `read(MAX_UPLOAD_BYTES+1)`, validação de imagem e `is_relative_to`/parents; não foram adicionados testes novos nesta missão (ver limitações). |
| Webhooks | segredo ausente/assinatura inválida; corpo gigante; rotação | PIX/alertas falham fechado (503/401/403) em revisão de código; WhatsApp Cloud tem 13 testes, incluindo 413 para corpo > 256 KiB e rotação de segredo/verify token sem restart (GFS-SEC-016). |
| Sessão/JWT | `alg` diferente, `exp` ausente, segredo curto em produção | Revisão de código de `jwt_crypto.py`/`operator_token.py`: HS256 fixo, `exp` obrigatório, `ENVIRONMENT=production` exige segredo forte e falha fechado. |
| CI/CD | `GITHUB_TOKEN` amplo | `permissions: contents: read` no topo dos workflows corrigidos; job de push mantém `packages: write` somente no job. |
| Segredos | `.env*` locais e `SECURITY-PROFILE.md` | `git check-ignore` confirma bloqueio; histórico consultado dos `.env*` não retornou commits. |

## 4. O que NÃO foi testado / limitações

- **Suíte backend completa**: em execução final na consolidação de 31/12/2026
  (resultado registrado em `docs/engineering/GLOBAL-CONSOLIDATION-REPORT.md`);
  na execução anterior, `test_company_context_fail_closed` apresentou timeout
  que não se reproduziu isoladamente em 31/12/2026. A suíte direcionada de 336
  testes passou, somada a 13 testes do webhook e 40 da combinação de integrações.
- **Nenhum teste E2E de frontend/desktop/mobile** foi executado nesta missão.
- **Nenhum teste de carga/doS**, pentest externo, fuzzing ou avaliação adversarial
  de prompt injection foi executado.
- **SCA de dependências**: o job Trivy do CI (imagens backend/frontend/whatsapp/agent,
  CRITICAL/HIGH, `ignore-unfixed`) executou em 31/12/2026 e detectou 4 CVEs HIGH
  em `ws@8.23.1` no WhatsApp, corrigidas para `ws@8.23.4`. `pip-audit`, locks
  com hash no backend, Gitleaks e Semgrep continuam não executados; `npm audit`
  local no WhatsApp reportou 8 moderadas após a correção.
- **Produção/Home Server**: sem acesso a containers, banco, backups, Caddy, Zrok,
  Cloudflare, DNS, portas ou firewall; nenhuma verificação de configuração real
  de produção foi feita. `ENVIRONMENT=production`, `DEBUG=false`, segredos fortes,
  cofre e rotação de chaves permanecem premissas a confirmar pelo proprietário.
- **Integrações externas reais**: nenhuma chamada real a PSP, Meta, provedores de
  IA ou sites de revendas foi feita com dados reais.
- **Telefonia**: apenas teste de máquina de estados existente
  (`test_telephony_bridge.py`); não há teste de autenticação/abuso porque a ponte
  não está exposta e o Gate C está fechado.
- **Restauração de backup / retenção**: não executada (GFS-SEC-018).

## 5. Higiene dos dados de teste

- Testes usam banco SQLite temporário do `conftest.py`; a fixture de login usa
  senha sintética de teste e credenciais de serviço sintéticas.
- Nenhum valor real de `.env*`/segredo foi impresso ou gravado nos artefatos.
- Evidências de código são trechos e caminhos; respostas de API contêm apenas
  mensagens genéricas/sintéticas.
- A chave privada em `server-app/tests/fixtures/tls-fixture.cjs` é material
  autoassinado de teste, documentado como fixture e não usado em produção
  (GFS-SEC-015).

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## Atualização 2026-12-31 — Testes PIX / Rust

- `backend/tests/test_pix_service.py`, `test_psp_gateway.py`, `test_payment_persistence.py`, `test_pix_audit_hardening.py`, `test_pay_core_client.py`: **78 passed**.
- `backend/tests/test_finance_p3.py`, `test_payment_contract.py`: **58 passed**; `test_app_integrity.py`: 4 passed após allowlist declarada para `pix_webhook_events` (inbox interno sem tela).
- Suíte completa do backend: 3695 passed, 41 skipped, 1 failed (asserção legada de vírgula no BR Code em `test_money_decimal_adversarial.py`); assertion corrigida para ponto decimal (`24 passed` no arquivo após ajuste; suíte completa não repetida). Não usar como garantia de segurança.
- Rust: `cargo test --all-targets` em container `rust:1-slim-bookworm`: **8 passed**. Benchmark release (20k iterações): build BR Code 21,61 µs/op; validate 7,39 µs/op; HMAC 5,81 µs/op.
- Não executado: PSP real/sandbox, carga/concorrência, E2E Playwright nesta sessão, migração em PostgreSQL de produção, `cargo audit`.
