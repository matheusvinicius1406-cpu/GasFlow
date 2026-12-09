# Homologação 2026-12-09 — o que foi provado e o que está bloqueado

Complemento operacional de `03-CONSOLIDACAO-2026-12-09.md`. Registra só o que
foi **executado** nesta máquina, o que é **simulado** e o que depende de
ambiente externo.

## 1. Estado publicado

- `main` = `04485c3` antes desta rodada (sincronizado com o remoto, árvore limpa).
- 1 branch remota (`main`), 0 PRs abertos, 0 issues abertas.
- Checks do commit `04485c3`: CI = SUCCESS, E2E = SUCCESS, Build & Push = SUCCESS.
- 20 tags, sendo 7 de arquivo (`archive/*`).

## 2. WhatsApp — `whatsapp-web.js` fica

O pacote **não** é peso morto:

- `src/provider/provider-manager.ts` importa `whatsapp-web.js` e monta o
  `WhatsAppWebJsProvider` para o rollback `WA_ENGINE=wwebjs`.
- O motor de produção é Baileys (`src/provider/baileys-engine.ts`); o wwebjs é
  o caminho de volta documentado no `Dockerfile` (`BUILD_WWEBJS=1`) e no
  `puppeteer.config.cjs`.
- Todas as 18 ocorrências do `npm audit` (11 high) vêm dessa árvore
  (puppeteer, chromium-bidi, archiver, tar-fs, zod). Não há correção disponível
  sem trocar a lib.
- A falha que derrubava o Trivy (`CVE-2026-59972`, Zip Slip no `unzipper`) já
  está fechada pelo override `unzipper@^0.12.4` (resolveu 0.12.5).

Decisão: **manter** `whatsapp-web.js`. Remover só seria correto junto com a
remoção do rollback, que é uma decisão de produto, não de limpeza. Registrado
como pendência de dívida técnica.

## 3. Fluxo integrado executado (backend real, SQLite local)

Script de homologação com dados de teste, contra o backend rodando de verdade
(`uvicorn`, `/health` 200):

| Passo | Rota | Resultado |
| --- | --- | --- |
| Login | `POST /auth/login` | 200 + JWT |
| Produto | `POST /products/` | 200 |
| Cliente | `POST /clients/` | 200 |
| Pedido | `POST /orders/` | 200 |
| Status do pedido | `PATCH /orders/{cod}/status` | 200 |
| Cliente 360 | `GET /clients/{cod}/360` | 200 |
| Entregador | `POST /delivery/drivers` | 201 |
| Entrega | `POST /delivery/deliveries` | 200 |
| Atribuição | `PATCH /delivery/deliveries/{id}/assign` | 200 |
| Conclusão | `PATCH /delivery/deliveries/{id}/status` `DELIVERED` | 200 |
| Estoque após entrega | `GET /inventory/{cod}` | 10 → 8 |
| Recebíveis | `GET /finance/receivables` | 200 |
| Relatório diário | `GET /finance/reports/daily` | 200 |

Não executado: mensagem de WhatsApp real (exige pareamento de número) e
pagamento confirmado (exige o fluxo de caixa com sessão aberta).

## 4. Defeitos encontrados e corrigidos

1. **Produto nascia com estoque e o pedido recusava.** `POST /products/` aceita
   `estoque`, mas desde a FASE 7 a autoridade é a tabela `inventory`: o produto
   era gravado e o primeiro pedido falhava com "Estoque insuficiente ...
   Disponível: 0". Correção: o cadastro semeia a entrada inicial no inventário
   (`add_stock_atomic`, motivo "Estoque inicial").
2. **Teste dependente de ordem.** `test_jobs_list_and_order_jobs` só passava
   depois de `test_print_creates_job_with_real_payload`; isolado falhava.
   Agora o próprio teste cria o pedido e dispara a impressão.

## 5. Bloqueios reais deste ambiente

- Sem Docker: Home Server (containers, Caddy, PostgreSQL de produção),
  `docker-compose.e2e.yml` local e teste de restauração de backup não rodam aqui.
  O que cobre isso hoje é o CI (job Migrations em PostgreSQL 16, workflow E2E e
  Build & Push das 4 imagens).
- Sem Java/Gradle/Android SDK: APK não é gerado nesta máquina.
- Sem chaves de IA: multi-provider validado só com testes simulados.
- Sem root: o Chromium do Playwright não abre (falta `libglib-2.0.so.0`), então
  não houve inspeção visual por screenshot.
- Empacotamento Desktop: `electron-builder --linux dir` gera o pacote, mas o alvo
  real é Windows (`--win`) e faltam os artefatos `backend/dist/gasflow-backend.exe`
  e `frontend/dist` na árvore no momento do empacotamento.
