# REMEDIAÇÃO — GASFLOW SECURITY MASTER

**Data:** 30/12/2026 (atualizado em 31/12/2026 na consolidação global) · **Base:**
`main` `d5fb51c4` (versão 1.4.0) + correções da consolidação global (PR #132).
**Escopo das mudanças:** worktree local `C:\Dev\GasFlow` e branch de consolidação;
sem release, deploy, reboot ou alteração de produção/Home Server/Caddy/Zrok/
Cloudflare/DNS/portas/firewall/containers/volumes/banco/backups.
**Princípio:** cada correção foi pequena, reversível, testável e feita após
confirmação no código; nenhum dado real, áudio real ou valor de segredo foi usado.

## 1. Correções aplicadas localmente

| Achado | Arquivos alterados/criados | Correção aplicada | Regressão/verificação |
|---|---|---|---|
| GFS-SEC-001 | `backend/app/main.py` | Fallback SPA passou a usar `_resolve_spa_file` com `Path.resolve()` + `is_relative_to(dist)`; exclusão do middleware passou a exigir caminho exato ou prefixo com segmento (`/api` ou `/api/...`), evitando irmão com prefixo textual. | `test_spa_file_rejects_sibling_prefix_escape` (irmão `dist-backup/secret.txt` e `../` retornam `None`; arquivo válido é servido). |
| GFS-SEC-002 | `backend/app/presentation/api/voice_call_ws.py` (arquivo novo do working tree de voz) | `_verify_token` propaga `ctx.permissions` reais e `must_change_password`; conexão sem `ai.use`/`admin.*` ou com troca de senha pendente recebe close 4003 antes do `accept`; `language` validado por regex; mime validado por regex e tamanho máximo; mensagem limitada a 1.500.000 chars; áudio decodificado limitado a 1 MB; base64 com `validate=True`; close 1009 ao exceder mensagem/áudio; `ToolIdentity` usa as permissões reais. | `test_voice_verify_token_propagates_real_permissions`, `test_voice_ws_rejects_user_without_ai_use`, `test_voice_ws_rejects_invalid_language`, `test_voice_ws_enforces_message_and_audio_limits`. |
| GFS-SEC-003 | `backend/app/presentation/api/core/auth.py` | `CreateUserRequest.password` passou a exigir mínimo de 8 caracteres e pelo menos uma letra e um dígito; troca de senha mantém política mais forte existente. `AuthService.create_user` direto não foi alterado para preservar chamadas internas/fixtures. | `test_create_user_rejects_weak_password` (422 para `abc123`, `abcdefgh`, `12345678`). |
| GFS-SEC-004 | `backend/app/presentation/api/core/auth.py`, `backend/app/presentation/api/ai.py` | `GET /auth/audit` e `GET /ai/audit` passaram a usar `Query(default=50, ge=1, le=500)`. | `test_audit_endpoints_bound_limit` (422 para `limit=100000` e `limit=0`; 200 para valores válidos). |
| GFS-SEC-005 | `backend/app/presentation/api/ai.py` | `GET /ai/audit` passou de `get_tenant_context` para `require_permission("ai.use")`, alinhado às demais rotas de IA. | `test_audit_endpoints_bound_limit`, `test_ai_audit_forbidden_for_role_without_ai_use` (DRIVER → 403). |
| GFS-SEC-006 | `backend/app/core/outbound_url.py` (novo), `backend/app/presentation/api/integrations.py`, `backend/app/application/integrations/import_service.py`, `backend/tests/conftest.py` | Validação de sintaxe http/https, host e ausência de userinfo em create/update; `assert_safe_outbound_url` resolve DNS e bloqueia loopback/privado/link-local/multicast/reservado/unspecified por padrão; `test_connection` valida cada hop de redirect (máximo 3) e só envia auth/headers ao mesmo origin; opt-in explícito `INTEGRATION_ALLOW_PRIVATE_NETWORK=1` apenas para laboratório/testes (fixado no `conftest.py` para o servidor local dos testes). | `test_outbound_url_validation_and_private_block`, `test_integration_schema_rejects_non_http_base_url`; `test_integrations.py` executado com sucesso. |
| GFS-SEC-007 | `backend/app/core/security_headers.py` | Adicionado `Permissions-Policy: camera=(), microphone=(self), geolocation=(self), payment=(), usb=()`. | `test_security_headers_include_permissions_policy`. |
| GFS-SEC-010 | `.github/workflows/ci.yml`, `.github/workflows/e2e.yml`, `.github/workflows/build-push.yml` | Adicionado `permissions: contents: read` no topo; job `build-and-push` mantém `packages: write` apenas no job para publicar no GHCR. | Revisão YAML/diff; workflow não executado no GitHub nesta missão. |
| GFS-SEC-011 (template) | `backend/.env.example`, `.gitignore` | Template rastreado passou de `DEBUG=True` para `DEBUG=False`; adicionado `/SECURITY-PROFILE.md` ao `.gitignore` (perfil privado fora do Git, docs sanitizados em `docs/security-master/`). `.env` local ignorado não foi alterado. | `git check-ignore -v SECURITY-PROFILE.md` e `.env`; `git ls-files` confirma que perfil e docs novos não estão versionados nesta missão. |
| GFS-SEC-016 | `backend/app/presentation/api/whatsapp/cloud_webhook.py`, `backend/tests/test_whatsapp_cloud_webhook_api.py` | Segredo e verify token passaram a ser lidos do ambiente por request (`_app_secret`/`_verify_token`), permitindo rotação sem restart; corpo limitado a 256 KiB (checagem de `Content-Length` antes da leitura e do tamanho efetivo depois → 413); autenticação HMAC extraída em `_authenticate` antes do parsing. Rate limit por IP dedicado não foi adicionado (permanece o limite global/proxy). | `test_body_over_limit_is_413`, `test_secret_rotated_without_reload_uses_new_value`, `test_verify_token_rotated_without_reload_uses_new_value`; arquivo com **13 passed**. |
| GFS-SEC-017 | `backend/tests/test_integrations.py` | `test_auth_config_fica_cifrado_e_nunca_volta_pela_api` passou a remover a integração cifrada que cria (antes ficava no SQLite de teste com chave efêmera e quebrava `test_integration_agent_credentials.py` com 503). | Execução combinada `test_integrations.py` + `test_integration_agent_credentials.py` + webhook: **40 passed**; `test_company_context_fail_closed.py` isolado: **7 passed**. |

## 2. Correções/mitigações não aplicadas nesta missão (deferidas com motivo)

| Achado | Status | Motivo para não alterar agora | Ação necessária antes de liberar |
|---|---|---|---|
| GFS-SEC-008 | Aberto P2 | Trocar sessão web de `localStorage` para cookie httpOnly exige contrato coordenado backend (`Set-Cookie`, refresh/logout, Origin/Referer) + frontend + realtime + CSP com hash/nonce do splash; mudança estrutural de autenticação não deve ser feita às pressas sem E2E. | Implementar cookie httpOnly/Secure/SameSite + checagem Origin; ligar `VITE_SESSION_COOKIE_MODE=1`; remover tokens legados do localStorage; externalizar/hashear splash e endurecer CSP; testar XSS/sessão e realtime. |
| GFS-SEC-009 | Parcial P2 | `pip-audit` não está instalado no venv de CI; restam locks com hash no backend e SAST/secret scan (gitleaks/Semgrep). O CI já tem Trivy bloqueante (imagens backend/frontend/whatsapp/agent), que em 31/12/2026 detectou e permitiu corrigir 4 CVEs HIGH em `ws@8.23.1` no WhatsApp (override/lock para `ws@8.23.4`). `npm audit` local restou com 8 moderadas no WhatsApp. | Adicionar locks/constraints com hashes, `pip-audit`/npm audit e gitleaks/Semgrep no CI, Dependabot/Renovate, SBOM; executar SCA com acesso controlado e corrigir CVEs confirmadas. |
| GFS-SEC-011 (ambiente local) | Aceito com ressalva P3 | `.env`, `backend/.env` (DEBUG local) e outros `.env*` ignorados contêm segredos de desenvolvimento/lab; não foram impressos nem alterados para não interromper o ambiente local. Histórico Git consultado não contém commits desses caminhos. | Confirmar `DEBUG=false` e `ENVIRONMENT=production` no host real; usar cofre/gerenciador de segredos; rotacionar credenciais de lab se houver suspeita; revisar permissões do disco. |
| GFS-SEC-012 | Aberto/Gate C P2 | `telephony/bridge.py` não tem rota de rede exposta; adicionar autenticação/limites exige decisão de arquitetura do gateway SIP/PBX e contrato de telefonia. | Gate C: autenticação por tronco (mTLS/token), limites de payload/áudio/taxa, estado/timeout por chamada, allowlist, logs sanitizados, testes de abuso e consentimento/gravação. |
| GFS-SEC-013 | Parcial/não testado P2 | Controles de custo zero/allowlist/aprovação humana existem, mas não há suíte adversarial de prompt injection; criar testes exige definir política de ferramentas/saída e cenários sintéticos. | Suíte de injeção direta/indireta (pedido, produto, mensagem WhatsApp, system prompt), validação de saída, menor privilégio, revisão de propostas suspeitas; manter aprovação humana para escrita. |
| GFS-SEC-014 | Aceito com ressalva P3 | Adicionar timestamp/nonce/validação de valor/tenant ao webhook PIX exige alinhamento com o PSP e migração de contrato; idempotência por status `PENDING` já limita replay. | Definir assinatura com timestamp/nonce/janela e validação de valor/moeda/tenant; consultar PSP quando possível; testes de replay e divergência; rotação de segredo. |
| GFS-SEC-017 (timeout) | Observação P3 | O timeout de `test_company_context_fail_closed` não se reproduziu em 31/12/2026 (7 passed isolado); o isolamento de integrações foi corrigido (linha na seção 1). | Acompanhar na suíte completa/CI; investigar somente se reaparecer. |
| GFS-SEC-018 | Aberto/não testado P2 | Política única de retenção e teste de restauração de backup exigem decisão do proprietário/apoio jurídico e acesso a ambiente isolado; não houve acesso ao Home Server/backups reais. | Homologar prazos por categoria, rotina de expurgo/anonimização, procedimento de direitos do titular, tratamento de backups e teste periódico de restore sem dados reais. |

## 3. Documentação e privacidade

- Criado `SECURITY-PROFILE.md` privado na raiz (ignorado pelo Git) com arquitetura,
  ativos, superfícies, provedores, gates e limitações.
- Criados em `docs/security-master/` (sanitizados, sem segredos/PII reais):
  `BASELINE.md`, `DATA-FLOW-AND-PRIVACY.md`, `THREAT-MODEL.md`, `FINDINGS.md`,
  `REMEDIATION.md`, `SECURITY-TESTS.md`, `PROVIDER-PRIVACY-MATRIX.md`,
  `SECURITY-GATES.md`, `EXECUTIVE-REPORT.md`.
- Documentos preexistentes em `docs/security/` e a homologação de voz em
  `docs/gasflow-ai/HOMOLOGACAO-VOZ-2026-12-30.md` foram conciliados, sem tratar
  seus resultados como garantia automática de segurança.

## 4. Verificações executadas após as correções

Comandos detalhados e limitações em `SECURITY-TESTS.md`:

- Regressões novas: `11 passed` (`tests/test_security_master_regressions.py`).
- Suíte direcionada de segurança/IA/voz/integrações: `336 passed` em 15 arquivos.
- Webhook WhatsApp Cloud: `13 passed` (`tests/test_whatsapp_cloud_webhook_api.py`).
- Isolamento de integrações (GFS-SEC-017): execução combinada
  `test_whatsapp_cloud_webhook_api.py tests/test_integrations.py tests/test_integration_agent_credentials.py`
  → `40 passed`; `tests/test_company_context_fail_closed.py` isolado → `7 passed`.
- Ruff: `All checks passed!`
- Mypy: `Success: no issues found in 439 source files`
- `quick_scan.py`: antes/depois registrados em `BASELINE.md` e
  `SECURITY-TESTS.md`; candidatos encontrados são fixtures/docs/locais ignorados
  ou chaves sintéticas de teste, sem segredo real em arquivo rastreado.
- `git check-ignore`: confirma `.env*` locais e `SECURITY-PROFILE.md` ignorados;
  `docs/security-master/` não está ignorado (fica disponível para revisão/commit
  do proprietário).

## 5. Reversão e limite de responsabilidade

- As correções foram commitadas na consolidação global (PR #132) e integradas à
  `main`; não houve deploy. Revisão por `git log`/`git show`; não usar
  reset/checkout destrutivo.
- As correções são locais e reversíveis, mas **não foram validadas em produção**
  nem substituem pentest, SCA, avaliação jurídica LGPD ou aprovação humana dos
  gates de voz/telefonia/marketing.

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## 5. Atualização 2026-12-31 — Missão PIX

| Achado | Arquivos | Correção | Teste |
|---|---|---|---|
| GFS-SEC-014 / PIX-A01..A11 | `pix_service.py`, `models.py`, `service.py`, `payments.py`, `payment_model.py`, `payment_repository.py`, `config.py`, migração `d4e5f6a7b8c9` | BR Code com ponto decimal e validador TLV/CRC/limites; webhook com `event_id`/timestamp/valor/moeda/recebedor/tenant/limite/inbox; RBAC e DTO mascarado; rota `/summary`; estorno PIX bloqueado; transições validadas; `external_id`/`provider` PIX | `test_pix_audit_hardening.py`, `test_psp_gateway.py`, `test_pix_service.py`, `test_payment_persistence.py`: 78 passed; regressão finance/contrato 58 passed |
| GFS-SEC-019 (novo) | `services/gasflow-pay-core/`, `backend/app/infrastructure/payment/pay_core_client.py` | Núcleo Rust interno experimental: BR Code/validador, domínio/estado, webhook, API `internal/v1` com token, cliente Python desligado | Rust 8 passed em container; cliente testado com `httpx.MockTransport`; benchmark baseline registrado |

Pendências mantidas: PSP real não identificado, custos não aprovados, sem
sandbox/liquidação/conciliação; Rust sem CI/SCA/persistência durável; migração
não aplicada em produção; sem commit/push/deploy. Gate P fechado.
