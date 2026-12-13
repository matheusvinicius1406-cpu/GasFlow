# GASFLOW — Relatório geral da missão de finalização

Data: 2026-12-13
Repositório: `GasFlow`
Branch: `main` — HEAD `79a32ec` (nenhum commit/push/merge/deploy feito)
Agente: Buffy (Freebuff Desktop)

## Resumo do que mudou

1. **Descoberta dinâmica de servidor (FASE D)**: identidade estável
   (`server_id` + chave Ed25519 + fingerprint), endpoint público
   `/.well-known/gasflow-server.json` e app que aprende os endpoints LAN atuais
   e recusa servidor com identidade diferente.
2. **IP fora do código**: `mobile/version.json` sem IP; o build de laboratório
   injeta `GASFLOW_LAN_FALLBACK`. O teste de contrato do app voltou a passar.
3. **Readiness honesto**: `/ready` agora devolve 503 quando o PostgreSQL (ou o
   Redis crítico) está indisponível, em vez de 200 com "degraded".
4. **Teste de perfil do Home Server**: parou de falhar por causa do `.env` de
   desenvolvimento (`FRONTEND_PORT=5173`).
5. **Design tokens do frontend** alinhados à identidade oficial
   (Obsidian/Grafite/Laranja Energia/Dourado) e fontes Sora + Inter carregadas.

## Arquivos alterados/criados

Novos:
- `backend/app/application/security/server_identity.py`
- `backend/app/presentation/api/core/discovery.py`
- `backend/tests/test_server_identity.py`
- `backend/tests/test_readiness_status.py`
- `mobile/src/logic/serverDiscovery.ts`
- `mobile/tests/serverDiscovery.test.ts`

Alterados:
- `backend/app/main.py`, `backend/app/api/v1/router.py`
- `backend/app/presentation/api/core/health.py`
- `backend/tests/test_ops01b_homeserver_profile.py`
- `mobile/App.tsx`, `mobile/src/logic/connectionManager.ts`
- `mobile/scripts/sync-version.mjs`, `mobile/version.json` (+ gerados)
- `frontend/src/index.css`, `frontend/index.html`
- `docker-compose.homeserver.yml`, `.env.production.example`

Também permanecem sem commit as mudanças da sessão de 12/12
(`wired.tsx`, `deliveryFlow.ts`, `DeliveryDetailScreen.tsx`, versão 1.2.5).

## Testes executados hoje

| Suíte | Resultado |
|---|---|
| Backend completo (`-m "not slow"`) | 2997 passam; 2 falhas encontradas e corrigidas |
| Backend: arquivos afetados após correção | 52/52 passam |
| Backend: IA (`-m "not slow and not live"`) | 173 passam |
| Backend: `test_mobile_version.py` | 7/7 |
| Mobile (`node --test`) | 306/306 |
| Mobile typecheck | exit 0 |
| Frontend (`vitest run`) | 489/489 |
| Frontend build | exit 0 |
| Desktop build + testes | 200/200, exit 0 |
| Descoberta no backend de laboratório (8010 e relay 8090) | 200 com JSON válido |
| `server_id` estável após restart | sim |

## Matriz de aprovação

| Item | Estado | Base |
|---|---|---|
| Inventário e preservação (FASE A) | **APROVADO** | git + serviços conferidos |
| Diagnóstico de performance (FASE B) | **APROVADO** | medições em `evidence/` |
| Suíte do backend (exceto slow/live) | **APROVADO** | 2997 → falhas corrigidas |
| Readiness com 503 | **APROVADO** | 3 testes novos |
| Identidade do servidor | **APROVADO** | 7 testes + chamada real |
| Documento `/.well-known` | **APROVADO** | 200 no lab e no relay |
| App descobre LAN dinamicamente | **TESTADO** (unidade) | 9 testes |
| IP fora do código/APK | **APROVADO** | teste de contrato do app |
| Homologação com troca real de IP/DHCP/Wi-Fi | **NÃO EXECUTADO** | — |
| Acesso externo pelo Zrok | **BLOQUEADO** | `/health` público = 502 |
| Home Server com o novo compose | **BLOQUEADO** | falta recriar o backend no WSL |
| IA: chamada real por provedor | **BLOQUEADO** | chaves vazias |
| IA: camada/fallback/limites | **TESTADO** | 173 testes |
| Frontend: testes + build | **APROVADO** | 489 + build |
| Frontend: aparência/identidade visual | **NÃO EXECUTADO** | mudança não vista |
| Desktop | **APROVADO** | 200 testes + build |
| WhatsApp: serviço saudável | **APROVADO** | health 200 |
| WhatsApp: pareamento/envio real | **NÃO EXECUTADO** | sem conta autorizada |
| Atualização: manifesto + SHA-256 | **APROVADO** | testes de contrato |
| Atualização: assinatura/Range/rollback | **NÃO EXECUTADO** | ausente |
| Concorrência/estorno de estoque | **NÃO EXECUTADO** | — |

## Riscos e pendências

1. O endpoint público (`gasflow-server.shares.zrok.io`) responde 502. Até o
   share do Zrok voltar, o app só conecta pela LAN que já conhece.
2. O Home Server não foi recriado com as variáveis novas. O compose está
   pronto; falta `docker compose -f docker-compose.prod.yml -f
   docker-compose.homeserver.yml up -d backend` no WSL (não autorizado nesta
   janela).
3. O APK instalado no S10 é o 1.2.5 com IP gravado. Ele continua funcionando;
   um build novo passa a usar descoberta e não precisa de IP.
4. A mudança de cores/fontes do painel não foi vista por mim. Precisa de
   revisão visual.
5. Nada foi commitado. A árvore tem 2 mudanças de sessões diferentes; convém
   revisar por partes antes de commitar.

## Como reverter

- Descoberta: remover os 6 arquivos novos e reverter `main.py`,
  `api/v1/router.py`, `App.tsx`, `connectionManager.ts`,
  `docker-compose.homeserver.yml`, `.env.production.example`.
- Readiness: reverter `health.py` (e remover `test_readiness_status.py`).
- Design tokens: `git diff frontend/src/index.css frontend/index.html`.
- Não há migração de banco, nem alteração de dados.

## Estados da missão

- FASE A: **IMPLEMENTADA**
- FASE B: **MEDIDA**
- FASE C: **IMPLEMENTADA e TESTADA** (com itens não executados)
- FASE D: **IMPLEMENTADA e TESTADA** (homologação de rede pendente)
- FASE E: **BLOQUEADA** por credenciais
- FASE F: **PARCIAL** (assinatura/rollback ausentes)
- FASE G: **IMPLEMENTADA** (verificação visual pendente)
- FASE H: **VERIFICADA** (sem migração)
- FASE I: **SERVIÇO OK**, envio real não provado
- FASE J: integração mobile coberta pelos testes; ciclo físico feito em 12/12
- FASE K: **PARCIAL** — ver matriz acima
