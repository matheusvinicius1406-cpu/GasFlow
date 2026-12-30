# Segurança

Documento de referência para a postura de segurança do GasFlow. Complementa
[AUTH_AND_PERMISSIONS.md](AUTH_AND_PERMISSIONS.md) e
[security/repository-hygiene.md](../security/repository-hygiene.md).

## Controles existentes (evidência no código)

| Controle | Evidência |
|---|---|
| Hash de senha com bcrypt | `requirements.txt`, `application/security/auth_service.py` |
| JWT de acesso + refresh | `operator_jwt_refresh_tokens`, `test_auth_refresh_platform.py` |
| RBAC com permissões granulares | `domain/security/models.py` (`DEFAULT_PERMISSIONS`, `ROLE_PERMISSIONS`) |
| Credenciais service-to-service rotacionáveis | `service_credential_model`, migrations `a8b6c4d2e9f7`/`b9c7d5e3f1a2` |
| Header de serviço sem fallback JWT | `X-GasFlow-Key` (README e testes) |
| Security headers | `core/security_headers.py` |
| Rate limiting (memory/Redis) | `core/rate_limit.py`, `RATE_LIMIT_MODE` |
| CORS restrito por env | `CORS_ORIGINS` |
| Webhook de alertas com segredo | `alerts_webhook.py` (fail-closed 503 sem segredo) |
| Isolamento por tenant | `tenant_id` + `test_cross_tenant_isolation.py` |
| Idempotência por tenant | migration `e5a7c9d1f3b6` |
| Auditoria com before/after | migration `f2b9d4c6a8e0`, `/admin/audit` |
| LGPD: purge de localização em 90 dias | `main.py` `_inicializar_purge_lgpd` |
| LGPD: direito ao esquecimento | `application/lgpd/use_cases.py` (`_erase_marketing`, etc.) |
| Trivy no CI + `.trivyignore` | `.github/workflows`, `.trivyignore` |
| Pre-commit | `.pre-commit-config.yaml` |

## Superfícies sensíveis

1. **WhatsApp Baileys** — canal não oficial; exige caps anti-ban, quiet hours e
   `MARCOS_GAS_API_KEY` obrigatória em produção (boot aborta sem ela).
2. **Serviço WhatsApp** — `WA_UPLOADS_DIR` é allowlist de mídia; caminhos fora
   dela retornam 400.
3. **Rastreio público** — token opaco em `/track/:token`.
4. **Leads públicos** — honeypot + validação + rate limit.
5. **Credenciais de IA** — apenas no backend, nunca no cliente.
6. **Desktop** — segredos em `secrets-store` local; nunca no renderer.

## Riscos e pendências

| Nível | Achado | Recomendação |
|---|---|---|
| P1 | Instalador Windows de releases anteriores **sem assinatura de código** (documentado em `docs/STATUS_E_PLANO.md`, item D3) | Assinar o executável (certificado EV/OV) |
| P2 | `mobile/android/app/debug.keystore` versionado | É a keystore de *debug* padrão do Android; ainda assim, remover do repositório e gerar localmente |
| P2 | Três prefixos de rota | Inventário de endpoints e depreciação formal |
| P2 | Dependência de canal não oficial (Baileys) | Manter caminho Cloud API oficial; já existe adapter |
| P3 | Sem SAST/DAST além de Trivy | Adicionar Semgrep/Bandit ao CI |

> **Resolvido em 2026-12-30:** `desktop/dist` deixou de ser versionado; o build
> é gerado a partir de `desktop/src` por `npm run build` (e por `npm start` e
> `npm test`).

## LGPD — princípios aplicados

- **Finalidade e consentimento:** preferência de marketing por cliente
  (`OPTED_IN`/`OPTED_OUT`/`SUPPRESSED`/`BLOCKED`); o consentimento mais
  restritivo vence.
- **Minimização:** purge automático de localizações após 90 dias.
- **Segurança:** dados de contato e endereço ficam no banco do Home Server.
- **Transparência:** documentação de tratamento em
  [security/SECURITY_OFFLINE_PERSISTENCE_AUDIT.md](../security/SECURITY_OFFLINE_PERSISTENCE_AUDIT.md).

Para o módulo Marketing, qualquer coleta de lead/atribuição deve registrar
**base legal, finalidade e origem** — ver
[marketing/ARCHITECTURE.md](../marketing/ARCHITECTURE.md#lgpd-e-consentimento).

## Segredos no repositório

O `.gitignore` contém regras explícitas de higiene (2026-11-23) e há documento
próprio: [repository-hygiene.md](../security/repository-hygiene.md). Somente
arquivos `.env.example` são versionados. **Não remover** essas regras sem ler o
documento — elas evitam recontaminação de dados operacionais.
