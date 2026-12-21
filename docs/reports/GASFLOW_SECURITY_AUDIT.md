# GASFLOW — Auditoria de Segurança (atualizada em 21/12/2026)

Escopo: revisão estática e correções autorizadas de código/testes/configuração versionada. Sem deploy, sem alteração de dados operacionais, sem rotação de credenciais. Último commit de código com CI/E2E/Build verdes: `55a967b`. Correções novas desta rodada em `ba5f2d8` e `0bdc75e` (validação de CI em `17cdf45`).

## 0. Correções desta rodada (ciclo 2)

| Item | Arquivo | Correção | Teste |
|---|---|---|---|
| Token de importação em texto claro | `backend/app/infrastructure/repositories/integration_model.py`, `backend/app/presentation/api/integrations.py`, `backend/migrations/versions/b3e7f1a5c9d2_integration_token_hash.py` | Token passa a ser armazenado só como hash SHA-256 (hex único) + prefixo de 10 caracteres. `POST /integrations/import` compara hash em tempo constante (`hmac.compare_digest`) e recusa integração inativa. Listagem/GET nunca devolvem token; token completo só aparece na criação e na rotação. Migration faz backfill dos tokens existentes (agentes atuais continuam válidos) e tem downgrade documentado (gera tokens novos, pois o hash é irreversível). | `test_integrations.py` (token só em hash; rotação invalida antigo; inativa recusada), migration round-trip SQLite |
| Rate limit em falha do limiter | `backend/app/core/rate_limit.py` | Em exceção do backend (ex.: Redis cai entre o ping e o check), **toda** política tenta o limiter local antes de degradar (antes só `login`; `read`/público liberavam). Falha aberta só quando Redis e limiter local falham em política não sensível; `login` nega com 503. | `test_rate_limit_hardening.py`, `test_rate_limit_redis.py`, `test_rate_limit_behavior.py` |
| `METRICS_KEY` não repassada pelo compose | `docker-compose.prod.yml` | Backend passa a receber `METRICS_KEY=${METRICS_KEY:-}`; quando definida no deploy tem precedência sobre `WHATSAPP_SERVICE_KEY`. `.env.production` atual **não** define `METRICS_KEY` (verificado sem ler valores); ativação futura exige decisão do dono. | `docker compose config -q` exit 0; `test_sprint_1_3_security_hardening.py` |

## 1. Correções aplicadas no ciclo anterior (`77189a6`)

| Item | Arquivo | Correção | Teste |
|---|---|---|---|
| Ordem dos middlewares | `backend/app/main.py` | `SecurityHeadersMiddleware` passou a ser o mais externo da pilha (adicionado por último). Respostas curtas de CORS/preflight e de rate limit (429/503) agora recebem `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` e CSP. | `test_sprint_1_3_security_hardening.py` |
| Credencial de `/metrics` | `backend/app/main.py`, `backend/app/core/config.py` | Nova variável opcional `METRICS_KEY`. Quando definida, tem precedência e substitui a chave de serviço compartilhada (`WHATSAPP_SERVICE_KEY`). Sem `METRICS_KEY`, o comportamento anterior permanece (compatibilidade). | `test_metrics_dedicated_key_has_precedence` |
| Tamanho mínimo do segredo JWT em produção | `backend/app/application/security/jwt_crypto.py` | `resolve_jwt_secret` passa a recusar (erro explícito) segredo de ambiente com menos de 32 bytes quando `environment="production"`, conforme o contrato já documentado. Fora de produção segue aceitando valores de teste. | 3 testes em `test_sprint_1_3_security_hardening.py` |

## 2. Achados anteriores — situação atual

| Achado | Situação |
|---|---|
| `provider_factory` liberava `openai`/`hf` sem guarda de custo zero | **Corrigido** no commit `0eec88e` (`fix(ai): enforce explicit opt-in for paid-capable providers`), com testes (`test_ai_paid_provider_guard.py`). |
| `public_tracking_router` fora do espelho `/api` | **Corrigido** no commit `82b348f` (`fix(api): mirror all module routers under /api in embedded mode`). |
| Ordem de middlewares permitia respostas 429/preflight sem headers | **Corrigido** em `77189a6`. |
| `/metrics` compartilhava chave do WhatsApp | **Mitigado em código** com `METRICS_KEY` (opcional). Ativar em produção exige definição de nova credencial e deploy — **BLOQUEADO POR AUTORIZAÇÃO**. |
| Segredo JWT de ambiente sem mínimo de tamanho em produção | **Corrigido** em `77189a6`. |
| `admin-001` com 4 memberships → `AMBIGUOUS_MEMBERSHIP` | **Causa comprovada por dados** (3 memberships de laboratório + `default`). Comportamento fail-closed do código está correto e testado. Remediação de dados preparada em `GASFLOW_MASTER_STATUS.md` §5 — **BLOQUEADO POR AUTORIZAÇÃO**. |
| Tokens de integração importados (`POST /integrations/import`) em texto claro | **Corrigido em código** em `0bdc75e`: hash SHA-256 + prefixo, comparação em tempo constante, inativa recusada. Migration `b3e7f1a5c9d2` validada em SQLite (backfill/downgrade) e PostgreSQL zerado (CI Migrations). **Deploy da migration e rotação dos tokens existentes ficam para a janela autorizada.** |
| Rate limit padrão `memory` (multi-worker multiplica limite) | **Mitigado/verificado em código** — `docker-compose.prod.yml` usa `RATE_LIMIT_MODE=${RATE_LIMIT_MODE:-redis}`; `.env.production` define a variável (valor não verificado por política de não ler segredos). `BACKEND_WORKERS` definido; override homeserver indica 1 worker. Fallback local agora cobre todas as políticas (`ba5f2d8`). Confirmar valor efetivo na janela de deploy. |
| `/metrics` usa chave compartilhada enquanto `METRICS_KEY` não for configurada | **Código e compose prontos** (`METRICS_KEY` repassada em `docker-compose.prod.yml`); `.env.production` não define a chave. **Pendente de decisão do dono** (criar segredo e aplicar no deploy) — BLOQUEADO POR AUTORIZAÇÃO. |
| `resolve_jwt_secret` com arquivo gerado em produção | Já falha alto se arquivo existir com conteúdo inválido (`strict_if_invalid`). Mantido. |
| Desktop `dist/` versionado sem assinatura | Débito conhecido, sem alteração. |
| Sem SAST/DAST (apenas Trivy) | Pendente; Trivy está no CI. |

## 3. Revisão dos endpoints públicos (Sprint 2.3.3)

| Endpoint | Controles confirmados |
|---|---|
| `GET /public/catalog/products` | Rate limit por IP (60/min) + middleware global; somente produtos ativos do tenant `default`; sem id, estoque exato ou auditoria; preço via `money_to_json_number`. |
| `POST /public/orders` | `extra="forbid"`; honeypot; consentimento LGPD obrigatório; telefone normalizado e validado; rate limit por telefone (5/h) e IP (15/h); `Idempotency-Key` obrigatório com fingerprint do payload e TTL 24h; reserva atômica; retry de colisão de código com rollback; cliente resolvido pelo telefone (nunca por `client_codigo` do corpo); preço/estoque autoridade do backend; resposta sem PII; token de acompanhamento HMAC com escopo e TTL 7 dias (teto 30). |
| `POST /public/orders/track` | Código no formato 6 dígitos; rate limit por IP (30/15min) e por código (20/h); comparação de telefone com `hmac.compare_digest`; mesma resposta 404 para pedido inexistente e telefone divergente; resposta sem PII/endereço/telefone. |
| `POST /public/orders/track-by-token` | Token HMAC verificado (assinatura, escopo, expiração); resposta mínima sem PII. |
| `POST /public/contact` | `extra="forbid"`; honeypot; LGPD obrigatório; e-mail validado; rate limit por e-mail (3/h) e IP (10/h); persistência de lead + auditoria LGPD versionada sem PII. |
| `GET /public/contact/info` | Apenas URL WhatsApp https configurada por env (nunca inventa número) e versão do aviso. |
| `GET /public/tracking/{token}` | Token HMAC com escopo dedicado, expiração e epoch de revogação; sem PII (driver_id, lat/lng, timestamp). |

Nenhuma falha crítica ou alta foi identificada nesses endpoints nesta revisão. Itens de robustez futuros: rotação do segredo de acompanhamento, observabilidade de abuso (métricas/alertas de 429) e testes de carga controlada.

## 3.1 Dependabot — risco de dependências

- 7 PRs mesclados individualmente após CI verde no repo (110 Playwright, 111 cryptography >=51.0.1, 113 ESLint, 114 PyYAML, 115 prometheus-client, 116 grupo React, 117 grupo Vite); 118 já resolvido pelo 117; 112 (`protobuf` 7.x) **rejeitado** por incompatibilidade com `ortools==9.15.6755` (`protobuf<6.34`).
- `cryptography` 51.x foi verificado contra o uso do projeto (Ed25519/serialization) — sem breaking changes aplicáveis; wheels cp314 disponíveis.
- Nenhuma vulnerabilidade crítica/alta conhecida em aberto nos scans do CI (Trivy verde em `55a967b`).

## 4. Itens que exigem autorização antes de executar

1. Alteração de memberships/usuários no banco operacional para desbloquear o admin.
2. Deploy das correções desta rodada em produção (inclui migration `b3e7f1a5c9d2` que hasheia os tokens de integração existentes; agentes continuam funcionando após o backfill).
3. Definição/rotação de `METRICS_KEY` e demais segredos ativos.
4. Aplicação de migrations ou alteração de dados reais.
5. Publicação de endpoints/testes que gerem pedidos ou mensagens reais.
