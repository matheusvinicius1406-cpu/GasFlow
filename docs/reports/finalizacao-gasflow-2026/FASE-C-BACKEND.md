# GASFLOW — FASE C: Backend e banco

Data: 2026-12-13
Branch: `main` — HEAD `79a32ec` (as alterações abaixo estão sem commit)

## C.1 Mapa da arquitetura (verificado)

- `app/domain/*` — entidades e interfaces de repositório.
- `app/application/*` — casos de uso por domínio (ai, delivery, inventory,
  order, financial, whatsapp, guardian, security…).
- `app/infrastructure/*` — SQLAlchemy, Redis, IA, WhatsApp, realtime.
- `app/presentation/api/*` — routers.
- `app/api/v1/router.py` agrega 40+ routers sob `/api/v1`; `app/main.py`
  mantém as rotas raiz para compatibilidade.

Não há lógica de negócio nova nos routers além de orquestração; os domínios
críticos (entrega, estoque, financeiro) estão em `application/`.

## C.2 Execução da suíte completa

Primeira execução (`pytest -q --timeout=120`):

```
2 failed, 2997 passed, 41 skipped, 2 deselected
```

Tempo: 986 s (16 min). O teste de escala de 10k contatos
(`test_contacts_e2e.py`, marcado `slow`) estourou o timeout de 120 s e derrubou
o processo quando rodou sem filtro; por isso a suíte foi executada com
`-m "not slow"`. O marcador `slow` já existe e o pytest.ini documenta que esse
teste roda explicitamente no gate da etapa 9.

### As 2 falhas e a correção

1. `test_delivery_readiness_mobile_contracts.py::test_mobile_sources_have_no_hardcoded_private_hosts`
   - Causa: `mobile/src/generated/version.ts` continha `192.168.0.218`, herdado
     do build de laboratório de 12/12.
   - Correção: `mobile/version.json` agora tem `lanFallbackBaseUrl: ""` e o
     `sync-version.mjs` aceita `GASFLOW_LAN_FALLBACK` no build. O IP saiu do
     código; o build de laboratório injeta o endereço na hora.
   - Estado: **corrigido** — teste passa.

2. `test_ops01b_homeserver_profile.py::test_only_frontend_is_published_on_the_server`
   - Causa: o conftest importa a aplicação, que carrega `.env` de
     desenvolvimento no `os.environ` (`FRONTEND_PORT=5173`). Variável de
     ambiente vence o `--env-file` na interpolação do Compose, então o teste
     validava o perfil errado. Não era defeito do compose.
   - Correção: `_compose_env()` remove do subprocess as chaves do `--env-file`
     antes de chamar `docker compose config`.
   - Estado: **corrigido** — teste passa.

## C.3 Correção de observabilidade (readiness)

`/ready` devolvia **sempre HTTP 200** com `status: "degraded"` no corpo. Um
processo sem PostgreSQL parecia pronto para balanceador/guardião.

Agora:
- `/health` (liveness) continua 200 enquanto o processo responde.
- `/ready` devolve **503** quando uma dependência crítica (PostgreSQL, e Redis
  quando é o backend de rate limit) falha, e 200 quando está pronto.

O healthcheck do Docker usa `/health`; nenhum container passa a oscilar.

Testes novos: `backend/tests/test_readiness_status.py` (3/3).

## C.4 Outras verificações

- IA: 173 testes de multi-provider, OpenRouter, segurança e limites passam
  (`-m "not slow and not live"`).
- Idempotência de estoque: já comprovada no laboratório em 12/12 (replay
  devolve 400 e não duplica movimento). Não foi repetida nesta janela.
- Concorrência controlada e estorno/cancelamento: **NÃO EXECUTADOS**.

## C.5 Riscos

1. A suíte completa leva ~16 min neste PC. Rodar por domínio é mais seguro.
2. O teste `slow` de 10k contatos precisa de tempo próprio (>2,5 min).
3. Nenhum commit foi feito; as mudanças estão na árvore de trabalho.

## Estado da fase

| Item | Estado |
|---|---|
| Suíte completa (exceto `slow`/`live`) | **TESTADA** (2997 passam; 2 falhas corrigidas e revalidadas) |
| Readiness com código HTTP correto | **IMPLEMENTADA e TESTADA** |
| Estorno/cancelamento de estoque | NÃO EXECUTADO |
| Concorrência controlada | NÃO EXECUTADO |
| Migrações Alembic | Não alteradas |
