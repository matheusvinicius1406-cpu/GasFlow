# GASFLOW — AUDITORIA COMPLETA DE INTEGRAÇÃO SITE ↔ SISTEMA OPERACIONAL

**Data:** 22/12/2026
**Repositório:** `matheusvinicius1406-cpu/GasFlow` (branch `main`)
**Escopo:** auditoria somente leitura de código, banco, containers, logs, CI e testes isolados.
**Restrições cumpridas:** nenhum pedido, produto, preço, estoque, cliente, pagamento ou mensagem foi criado/alterado em produção; nenhum deploy, migration, restart, commit, push ou alteração de `.env`.

---

## 1. Resumo executivo

O site público está **publicado e funcional como interface**, mas hoje **não está conectado aos dados reais da operação**:

1. O catálogo público chama `GET /api/public/catalog/products` com o tenant fixo `default` (`PUBLIC_TENANT_ID = "default"` em `backend/app/presentation/api/public_catalog.py`).
2. No PostgreSQL de produção, a tabela `products` tem **6 linhas, todas do tenant `gasflow_home_server_lab`** — produtos sintéticos de laboratório (`Gas P13 (lab)`, `Agua 20L (lab)`), com preços 100,00 e 12,00. **Não existe nenhum registro no tenant `default`.**
3. Por isso a API pública em produção responde **HTTP 200 com `[]`** (corpo vazio). O site abre `/produtos` e `/pedir`, mas mostra “Nenhum produto disponível”.
4. O usuário administrador `admin` (`admin-001`) pertence ao tenant `default`. Ao entrar no painel, ele vê a base vazia (0 produtos, 0 pedidos, 0 clientes). Os dados existentes (5 pedidos, 5 entregas, 3 clientes, 1 entregador) pertencem ao tenant `gasflow_home_server_lab`, visível apenas para o usuário `lab_admin`.
5. O backend tem o fluxo de pedido público implementado e testado em ambiente isolado (criação, idempotência, preço congelado pelo servidor, LGPD, acompanhamento por token). Porém, sem produtos/estoque no tenant `default`, um `POST /api/public/orders` válido falharia com `Produto ... não encontrado` (422). Não executei o POST em produção, por proibição da missão.
6. Existem lacunas de integração **independentes** do catálogo vazio:
   - O pedido público é criado com `source=WEB` e grava no PostgreSQL, mas **não publica evento realtime** `order.created` (o painel só vê ao recarregar a lista).
   - **Concluir uma entrega não atualiza o status do pedido**. O débito de estoque ocorre em `DELIVERED`, mas o pedido continua em `PENDING/CONFIRMED/...` até um operador alterar manualmente. O acompanhamento do cliente lê apenas `order.status`, logo também fica desatualizado.
   - A **entrega não nasce do pedido**: o operador precisa digitar à mão `ID do Pedido`, `Código do Cliente` e `Nome do Cliente` na tela Entregas.
   - O débito de estoque na conclusão da entrega é **best-effort**: se falhar (ex.: estoque insuficiente), a entrega continua concluída e o erro só é logado.
   - Não existem regras de **taxa de entrega, área de atendimento, pedido mínimo ou horário de funcionamento**. A taxa pública é sempre 0.
   - **WhatsApp** (Baileys) está saudável como serviço, mas **não pareado** (diretório `baileys_auth` vazio, 0 mensagens/conversas). O botão de WhatsApp do site não aparece (`whatsapp_url: null`).
   - **Agent/importação** está implementado e homologado em ambiente isolado (ciclo anterior: 47/47), mas em produção há **0 integrações e 0 pedidos importados**; o agent não está no compose de produção.
   - **Pagamentos**: existe registro manual de pagamento (caixa + ledger + recebível + status do pedido) e código de PIX/PSP, mas em produção há **0 métodos de pagamento, 0 configurações PIX, 0 pagamentos e 0 recebíveis**.

**Conclusão do resumo:** o site é uma interface pública real, conectada ao backend e ao banco, mas **a operação real ainda não está ligada a ele**, porque o catálogo/estoque/pessoas estão vazios no tenant do site e o encadeamento pedido → entrega → status → acompanhamento depende de ações manuais.

---

## 2. Estado real do repositório e da produção

### 2.1 Git (confirmado em 22/12/2026)

| Item | Evidência |
|---|---|
| Branch | `main` |
| HEAD local | `a94d422f66cd643cbc709eb59bb5f8d813bfecc7` |
| `origin/main` | `66f33459e07dadb1978c428e4fa24f009649305a` |
| Situação | `main...origin/main [ahead 2]` |
| Commits locais não publicados | `56162fc` (`fix(frontend): exibe slogan oficial nas paginas publicas`), `a94d422` (`docs(reports): registra correcao da homepage publica em producao`) |
| Working tree (antes deste relatório) | limpo |
| Operações destrutivas | nenhuma executada |

Observação: os dois commits locais alteram somente frontend em produção (imagem nova já construída a partir deles) e documentação. O backend em produção corresponde ao código de `66f3345` (nenhum commit local alterou `backend/`).

### 2.2 Containers e imagens em produção (`gasflow-home-server`)

Todos os 6 containers **healthy**:

| Container | Imagem | Criada em | Situação |
|---|---|---|---|
| `gasflow-frontend` | `gasflow-home-server-frontend:latest` (`d3e5e0f66b06`, digest `sha256:d3e5e0f66b0627e1cd76d5de8b096dc71c3ab926396a362be86c6b74e62891ab`) | 22/12 13:12 | Up (healthy) |
| `gasflow-backend` | `gasflow-home-server-backend:latest` (`9503309a54dc`, digest `sha256:9503309a54dcfb3f2981c22c11aadaf77832a7afafb3267e67bc970cee50530d`) | 22/12 09:55 | Up (healthy) |
| `gasflow-whatsapp` | `gasflow-home-server-whatsapp:latest` (`23ffa1d205c3`) | 21/12 16:42 | Up (healthy) |
| `gasflow-caddy` | `caddy:2-alpine` | — | Up (healthy) |
| `gasflow-postgres` | `postgres:16-alpine` | — | Up (healthy) |
| `gasflow-redis` | `redis:7-alpine` | — | Up (healthy) |

Serviços do compose de produção: `postgres`, `redis`, `whatsapp`, `backend`, `frontend`, `caddy`. **Não há serviço `agent`, `relay` nem `osrm` no compose de produção.**

### 2.3 Evidências HTTP de produção (somente GET)

| URL | Resultado |
|---|---|
| `https://gasflow-server.shares.zrok.io/` | 200 |
| `.../produtos`, `/pedir`, `/acompanhar`, `/atendimento`, `/app/login`, `/app`, `/admin/users` | 200 (shell da SPA; 200 não prova funcionalidade) |
| `https://gasflow-server.shares.zrok.io/health` | 200 |
| `https://gasflow-server.shares.zrok.io/api/public/catalog/products` | **200, corpo `[]`** |
| `https://gasflow.home/api/public/catalog/products` (LAN) | **200, corpo `[]`** |
| `https://gasflow.home/api/public/contact/info` | 200, `{"whatsapp_url":null,"privacy_notice_version":"1.0"}` |
| Backend direto no container (`http://localhost:8000/public/catalog/products`) | `[]` |

### 2.4 Dados reais no PostgreSQL de produção (consultas somente leitura)

| Tabela | Conteúdo observado |
|---|---|
| `auth_tenants` | `default` (GasFlow), `labficta`, `labfictb`, `gasflow_home_server_lab` |
| `auth_users` / `auth_memberships` | `admin-001` só no tenant `default` (ADMIN); `lab_admin` (ADMIN), `lab_operador` (OPERATOR), `lab_entregador` (DRIVER) em `gasflow_home_server_lab`; operadores em `labficta`/`labfictb` |
| `products` | **6 linhas, todas `gasflow_home_server_lab`**: `000001` e `000002` = Gas P13 (lab) / Agua 20L (lab) (sem linha de inventário); `000003`–`000006` = repetição desses dois produtos. Preços 100,00 e 12,00. **0 linhas em `default`**. **Nenhum P45 em nenhum tenant.** |
| `inventory` | 4 linhas, todas `gasflow_home_server_lab` (`000003=50`, `000004=50`, `000005=95`, `000006=100`). **0 em `default`**. |
| `orders` | 5 pedidos, todos `gasflow_home_server_lab`, todos `source=MANUAL`, `status=PENDING`, `payment_status=PENDING`. **0 em `default`**. |
| `order_items` | 5 itens, todos do produto `000005` (Gas P13 (lab)). |
| `clients` | 3 clientes lab (`gasflow_home_server_lab`) + 1 em `labficta` + 1 em `labfictb`. |
| `delivery_drivers` | 1 entregador lab (`Entregador Sintetico Lab`). Nenhum real. |
| `delivery_records` | 5 registros lab. |
| `stock_movements` | 9 movimentos (carga inicial de laboratório etc.). |
| `product_segment_prices`, `segments`, `coupons` | 0 linhas cada. |
| `payment_methods`, `pix_configs`, `payments`, `receivables`, `financial_ledger`, `cash_sessions` | **0 linhas cada**. |
| `integrations`, `imported_orders` | 0 linhas cada. |
| `whatsapp_accounts` | 2 contas legadas em `default` (`primary` e `secondary`), **sem telefone**. |
| `whatsapp_messages`, `site_leads` | 0 linhas cada. |
| `service_credentials` | 1 linha: `agent`, tenant `default`, escopo `integration.agent`, ACTIVE. |
| `auth_audit_log` (`LGPD_PRIVACY_NOTICE_ACK`) | 0 linhas. |
| `idempotency_keys` | 10 linhas (9 do tenant lab com prefixo `act-...`; 1 em `default` com prefixo `hs-complete-...`). |
| Volume `baileys_auth` | **vazio** (`/app/baileys_auth` sem arquivos de sessão). |

**Leitura crítica:** o tenant canônico da empresa (`COMPANY_TENANT_ID = "default"`, em `backend/app/domain/security/models.py`) — usado pelo site, pelo público e pelo `admin` — está **vazio**. Os únicos dados existentes são de laboratório, em outro tenant.

---

## 3. Arquitetura atual do caminho Site → Backend → Banco

```
Navegador (React/TS)
  frontend/src/features/public/PublicCatalogPage.tsx, PublicOrderPage.tsx, PublicTrackPage.tsx, PublicContactPage.tsx
  frontend/src/features/public/publicApi.ts  (fetch cru, sem token; base /api)
        │
        ▼
Caddy (TLS) → nginx do container gasflow-frontend (SPA + proxy /api)
        │
        ▼
FastAPI (gasflow-backend)
  ├─ GET  /public/catalog/products        → public_catalog.py  → ProductRepository(default) + InventoryRepository(default)
  ├─ POST /public/orders                  → public_orders.py   → PublicOrderService(default) → CreateOrderUseCase
  ├─ POST /public/orders/track            → public_orders.py   → PublicOrderService.track_by_credentials
  ├─ POST /public/orders/track-by-token   → public_orders.py   → PublicOrderService.track_by_token
  ├─ GET  /public/contact/info            → public_contact.py
  └─ POST /public/contact                 → public_contact.py  → site_leads + auth_audit_log
        │
        ▼
PostgreSQL (tenant "default" para todo o público; tabelas compartilhadas: products, inventory, clients, orders, order_items, idempotency_keys, auth_audit_log)
```

O frontend público **não usa mocks, arrays de produtos nem preços fixos**. As páginas públicas chamam exclusivamente `publicApi.ts` (`/public/catalog/products`, `/public/orders`, `/public/orders/track*`, `/public/contact*`). A homepage é institucional (textos e “Como funciona”), sem catálogo embutido. A única ausência de dados reais no site vem do banco vazio no tenant `default`.

---

## 4. Matriz completa de integração

Legenda: **VERDE** = implementado/testado/comprovado no ambiente indicado; **AMARELO** = parcial ou só isolado; **VERMELHO** = ausente, vazio ou sem evidência; **CINZA** = depende de dados/credenciais/decisão externa.

| Componente | Implementado | Testado | Produção | Evidência | O que falta |
|---|---|---|---|---|---|
| Homepage `/` | VERDE | VERDE | VERDE | `frontend/src/features/public/PublicHomePage.tsx`, `PublicLayout.tsx`; Playwright de 22/12 registrado em `docs/reports/GASFLOW_PUBLIC_ROUTING_FIX_2026-12-22.md`; GET `/` 200 | Nada bloqueante (conteúdo institucional) |
| Catálogo `/produtos` | VERDE | VERDE | **VERMELHO** | `public_catalog.py`; `test_public_catalog.py` (passou); `publicPages.test.tsx` (passou); GET API = `[]` | Cadastrar produtos reais no tenant `default`; hoje só existem 2 SKUs lab noutro tenant; não há P45; schema não tem imagem/descrição/unidade/variantes |
| Preços | VERDE | VERDE | **VERMELHO** | `PublicProductResponse.preco`; `CreateOrderUseCase._unit_price` (backend autoridade; preço congelado em `order_items.unit_price`); `test_public_orders.py` | Cadastrar preços reais no tenant `default`; definir se `preco_cartao_1x/2x` existem; `product_segment_prices` vazio |
| Disponibilidade | VERDE | VERDE | **VERMELHO** | `public_catalog.py` usa `inventory.quantity > 0`; `test_public_orders.py` recusa produto sem estoque/inativo/outro tenant | Lançar saldo inicial real via `/inventory/{codigo}/entries` no tenant `default` |
| Pedido público `/pedir` | VERDE | VERDE (isolado) | **VERMELHO** (bloqueado pelo catálogo) | `public_orders.py`, `public_order_service.py`; 17 testes em `test_public_orders.py` passaram; POST não executado em prod | Catálogo+estoque no tenant `default`; depois teste controlado na URL pública; publicar evento realtime; validar `payment_method` |
| Cliente | VERDE | VERDE | **VERMELHO** | `PublicOrderService._resolve_client` (cria/acha por telefone normalizado no tenant `default`); testes passaram; 0 clientes default em prod | Nasce no primeiro pedido real; validar se há cadastro real a migrar (hoje só lab/labfict) |
| Painel administrativo | VERDE | AMARELO | **VERMELHO** | `/orders` usa `get_tenant_context`; admin logado em `default`; E2E interno em CI cria pedido via UI em ambiente semeado; não há E2E público→painel | Alinhar tenant; admin `default` hoje vê base vazia; falta E2E público→painel e evento realtime do pedido público |
| Estoque | VERDE | VERDE | **VERMELHO/CINZA** | `inventory_repository.py` (`deliver_stock_atomic`, `reverse_delivery_stock_atomic`); `test_inventory.py`, `test_inventory_full_empty.py`, `test_delivery_debit.py` passaram; 4 linhas lab / 0 default | Saldo real no `default`; decidir reserva/baixa; tratar falha de débito (hoje best-effort); não há reserva no pedido |
| Entrega | VERDE | VERDE | **VERMELHO** | `delivery_ops.py`, `delivery_persistence_repository.py`; `test_delivery_persistence.py`, `test_delivery_authorization.py` passaram; 5 entregas lab | Criar entrega a partir do pedido (hoje digitação manual); sincronizar status do pedido na conclusão; decidir taxa/área |
| Driver | VERDE | VERDE (unit/mobile) | **CINZA** | Endpoints `/driver/*`, `/v1/driver/*` com escopo tenant+driver (`driver_self.py`, `driver_api.py`); `test_driver_self_actions.py`, `test_driver_api.py` passaram; app mobile com fila offline (`mobile/src/logic/offlineQueue.ts`); 1 driver lab; sem homologação física | Parear dispositivo Android e homologar; definir relay/OSRM; sem credencial/dispositivo real |
| Financeiro | VERDE | VERDE | **CINZA** | `finance.py`, `application/financial/use_cases.py` (recebível no `CONFIRMED`, pagamento manual sincroniza `order.payment_status`+caixa+ledger); `test_finance_p3.py`, `test_finance_period_report.py` passaram; 0 pagamentos/recebíveis/métodos em prod | Decidir pagamento manual vs PSP; cadastrar `payment_methods` no `default`; homologar baixa/estorno/caixa com pedido real |
| Relatórios | VERDE | VERDE | **VERMELHO** | `finance_reports.py` lê `orders`/itens; `test_finance_period_report.py` passou; sem pedidos default | Dados reais no tenant `default` |
| Acompanhamento `/acompanhar` | VERDE | VERDE | **VERMELHO** | `public_orders.py` track/track-by-token; token HMAC escopo dedicado TTL 7 dias; `test_public_orders.py` (track) e `test_public_tracking.py` passaram; resposta mínima sem PII | Só funciona após pedido real no `default`; status reflete apenas `order.status` — precisa sync entrega→pedido |
| WhatsApp | **AMARELO** | VERDE | **CINZA** | Serviço Node+Baileys healthy; gateway Python com tool `create_order` (`gateway.py`); 2 contas legadas sem telefone; `baileys_auth` vazio; 0 mensagens; `whatsapp_url: null` | Parear número real (QR/sessão) e homologar envio/recebimento; configurar `public_contact_whatsapp_url` se quiser botão no site |
| Agent/importação | VERDE | VERDE (isolado) | **CINZA** | `agent/src/*`, `import_service.py`, `GET /integrations/agent/credentials`; credencial `agent` ACTIVE em `default`; `test_integrations.py`/`test_integration_dataflow.py` passaram; homologação isolada 47/47 do ciclo anterior; 0 integrações/importados em prod; sem container no compose | Configurar integração real de fornecedor/revenda e credencial de origem; executar em produção |
| Pagamentos (PSP/PIX) | **AMARELO** | VERDE | **CINZA** | Registro manual em `POST /finance/orders/{codigo}/payments`; `payments.py` tem PIX payload/webhook; `payment_methods=0`, `pix_configs=0`, `payments=0` | Decidir fluxo oficial manual (já suportado) ou PSP pago; se PSP, credenciais; cadastrar métodos |

### Percentual comprovado por módulo (metodologia explícita)

Critérios binários (parcial = 0,5): **C1** código conectado à API/fonte real (sem mock); **C2** teste automatizado verde cobrindo o fluxo; **C3** dados/funcionamento no tenant `default` em produção; **C4** comprovação em produção por leitura/observação; **C5** homologação ponta a ponta com execução real controlada. Percentual = soma/5.

| Módulo | C1 | C2 | C3 | C4 | C5 | % |
|---|---|---|---|---|---|---|
| Homepage | 1 | 1 | 1 | 1 | 1 | 100% |
| Catálogo | 1 | 1 | 0 | 0,5 | 0 | 50% |
| Preços | 1 | 1 | 0 | 0 | 0 | 40% |
| Disponibilidade | 1 | 1 | 0 | 0 | 0 | 40% |
| Pedido público | 1 | 1 | 0 | 0 | 0 | 40% |
| Cliente | 1 | 1 | 0 | 0 | 0 | 40% |
| Painel | 1 | 1 | 0 | 0,5 | 0 | 50% |
| Estoque | 1 | 1 | 0 | 0 | 0 | 40% |
| Entrega | 1 | 1 | 0 | 0 | 0 | 40% |
| Driver | 1 | 1 | 0 | 0 | 0 | 40% |
| Financeiro | 1 | 1 | 0 | 0 | 0 | 40% |
| Relatórios | 1 | 1 | 0 | 0 | 0 | 40% |
| Acompanhamento | 1 | 1 | 0 | 0 | 0 | 40% |
| WhatsApp | 0,5 | 1 | 0 | 0 | 0 | 30% |
| Agent | 1 | 1 | 0 | 0 | 0 | 40% |
| Pagamentos | 1 | 1 | 0 | 0 | 0 | 40% |

Média simples: **44,4%** (16 módulos). Esse número **não é nota de prontidão**: mede apenas evidência auditada. O bloqueio P0 (tenant `default` sem catálogo/estoque) impede a comprovação C3/C4/C5 em todos os módulos operacionais. A homologação isolada de 47/47 do ciclo anterior não foi contada como C4/C5 de produção.

---

## 5. Catálogo de produtos e fonte de preços

### 5.1 Respostas objetivas

1. **O catálogo público carrega registros reais do PostgreSQL?**  
   Ele consulta o PostgreSQL real via SQLAlchemy (`SQLAlchemyProductRepository` + `SQLAlchemyInventoryRepository`), mas **não retorna linhas**, porque lê o tenant `default` e só existem produtos no tenant `gasflow_home_server_lab`. Em produção: `[]`.

2. **Os preços vêm da API?**  
   Sim. `PublicProductResponse.preco` vem de `products.preco` (via `money_to_json_number`). O frontend só formata (`formatCurrency`); não recalcula nem inventa preço. O “Resumo do pedido” do site é apenas estimativa visual; o valor final vem da resposta do servidor.

3. **O frontend recalcula ou inventa valores?**  
   Não. `PublicCatalogPage.tsx` e `PublicOrderPage.tsx` usam `product.preco` da API; a estimativa local não é enviada como preço.

4. **O backend valida o preço recebido ou calcula novamente?**  
   O backend **ignora qualquer preço do corpo** (`PublicOrderCreate` tem `extra="forbid"`; `PublicOrderItem` aceita só `productCodigo` e `quantity`). O preço é calculado em `CreateOrderUseCase._unit_price`: preço padrão do produto, ou exceção em `product_segment_prices` para o segmento `client.tipo` (cliente público nasce com `tipo="CONSUMER"`, que hoje não tem linha na tabela). O preço é congelado em `order_items.unit_price`.

5. **O pedido salva um snapshot correto dos produtos, quantidades e preços?**  
   Sim. `CreateOrderUseCase._build_item` grava `product_codigo`, `product_nome`, `quantity`, `unit_price` e `subtotal` em `order_items`, e o pedido grava `subtotal/delivery_fee/discount/total`. Teste: `test_cria_pedido_com_regras_do_backend_e_prova_lgpd`.

6. **Produtos inativos podem ser comprados?**  
   Não. `listar_todos()` filtra `ativo == True`; `_build_item` recusa `not product.ativo`; teste `test_produto_inativo_inexistente_outro_tenant_ou_sem_estoque_422_sem_criar_cliente`.

7. **Estoque zerado é tratado corretamente?**  
   Sim na validação: catálogo marca `disponivel = quantity > 0`; pedido recusa `available < quantity`; sem linha de inventário, disponível = 0. Teste coberto.

8. **Há risco de vender quantidade superior à disponível?**  
   **Sim, parcialmente.** A checagem acontece só na criação do pedido e **não reserva estoque**. Vários pedidos `PENDING` podem ser aceitos contra o mesmo saldo. Na entrega, `deliver_stock_atomic` faz `UPDATE ... WHERE quantity >= :qty` (não deixa saldo negativo), mas se falhar, `_transition` captura a exceção e **apenas registra log** — a entrega fica `DELIVERED` sem débito de estoque. Não há alerta/compensação automática.

9. **A atualização do catálogo aparece no site sem rebuild do frontend?**  
   Sim, para os campos existentes: o site busca `/api/public/catalog/products` a cada carregamento. Não há cache de bundle para preços. (Não há cache de API identificado nesse fluxo.)

10. **Existe divergência entre cadastro administrativo, catálogo público e pedido?**  
    **Sim, de tenant/dados:** o cadastro existente está em `gasflow_home_server_lab`; o catálogo público e o `admin` usam `default`. Em regras, todos usam a mesma entidade `Product`/`Inventory` e o mesmo caso de uso de pedido. Também falta validação de `paymentMethod` contra `payment_methods` (aceita string livre até 40 caracteres).

### 5.2 Dados que o proprietário precisa fornecer (não inventar)

- Quais são os **SKUs reais** (código interno, nome, tipo/categoria) de P13, P45 e água mineral 20 L, e se há outros.
- **Preço de venda** de cada um; se há preço diferenciado no cartão (1x/2x) e se `cartao_habilitado` deve ser ativo.
- **Estoque inicial** (cheios e vazios) por produto.
- **Imagens, descrições, unidade de venda e variantes**: o schema atual de `products` e a resposta pública **não têm** imagem, descrição, unidade nem variantes. Incluir isso é evolução de produto, não ajuste de dado.
- Confirmar qual tenant é a operação oficial (`default`) e se algum dado de `gasflow_home_server_lab` deve ser descartado (recomendação: **não migrar dados sintéticos**; cadastrar dados reais no `default`).

---

## 6. Fluxo do pedido público

### 6.1 Caminho implementado

`PublicOrderPage.tsx` → `createPublicOrder(payload, idempotencyKey)` → `POST /api/public/orders` → `public_orders.create_public_order` → `PublicOrderService.create_order` → `CreateOrderUseCase.execute` → `orders` + `order_items` + `clients` (+ `idempotency_keys`, `auth_audit_log`).

### 6.2 Dados do pedido

| Campo | Regra |
|---|---|
| `customer.nome` | Obrigatório, 2–120 |
| `customer.telefone` | Obrigatório, 8–30; normalizado; 10–13 dígitos; identifica/cria cliente |
| `customer.rua`, `numero`, `bairro` | Obrigatórios |
| `customer.complemento`, `referencia` | Opcionais |
| `items[].productCodigo`, `quantity` | Obrigatórios; quantidade 1–100; 1–50 itens |
| `paymentMethod` | Opcional; texto livre (até 40) — **não validado contra métodos habilitados** |
| `notes` | Opcional, até 1000 |
| `lgpdConsent` | Obrigatório `true` |
| `website` | Honeypot; precisa estar vazio |
| `Idempotency-Key` | Header obrigatório (8–180 caracteres, prefixo interno `public_order:`) |
| Endereço | Montado em `address_snapshot` (`rua, numero - bairro (complemento) - Ref: referencia`) |
| Entrega / taxa | Não existe campo próprio de taxa/área; `delivery_fee` fica 0 |
| Observações | Persistidas em `orders.notes` |

### 6.3 Persistência e proteções (comprovadas por código e testes)

- Grava em PostgreSQL, tenant `default`; código de 6 dígitos via `proximo_codigo`, com retry em colisão (`_create_order_with_code_retry`).
- Cliente associado por telefone normalizado; nunca aceita `client_codigo` do corpo.
- Itens persistidos em `order_items` com preço congelado.
- Totais calculados no servidor (`_build_totals`).
- **Idempotência persistente** em `idempotency_keys`, reserva atômica, fingerprint SHA-256 do payload normalizado, TTL 24h; mesma chave + mesmo payload devolve o mesmo pedido; payload diferente → 409; chave expirada → novo pedido. Testes: `test_replay_mesma_chave_e_mesmo_payload_devolve_mesmo_pedido`, `test_mesma_chave_com_payload_diferente_conflita_409`, `test_chave_expirada_permite_novo_pedido`.
- **Honeypot** (`website`) rejeita com 400.
- **Rate limit** dedicado por telefone (5/h) e IP (15/h) via Redis (`RATE_LIMIT_MODE=redis` no backend de produção). Testes: `test_rate_limit_por_telefone`, `test_rate_limit_por_ip`.
- **LGPD**: consentimento obrigatório; prova versionada `LGPD_PRIVACY_NOTICE_ACK` em `auth_audit_log` sem PII.
- **PII**: resposta de criação e acompanhamento não devolve telefone/endereço; testes comprovam.

### 6.4 Regras comerciais

| Regra | Estado |
|---|---|
| Área de atendimento | **Inexistente** no backend e no frontend |
| Taxa de entrega | **Inexistente** (campo existe em `orders`, público não envia; total fica 0) |
| Pedido mínimo | **Inexistente** (só existe mínimo por cupom, não no pedido público) |
| Horário de funcionamento | **Inexistente** |
| Disponibilidade de produtos | Implementada (catálogo + validação no pedido), sem reserva |
| Restrição por localidade | **Inexistente** |
| Cancelamento/alteração pelo cliente | **Inexistente** no site; operador altera status no painel (`PATCH /orders/{codigo}/status`) |
| Forma de pagamento | Recebe string livre; não valida `payment_methods`; sem cobrança automática |

### 6.5 Lacuna realtime

`POST /api/orders` (interno) e o gateway WhatsApp publicam `publish_order_event(ORDER_CREATED, ...)`. **O pedido público não publica nenhum evento.** Assim, a lista de pedidos aberta no painel não atualiza em tempo real pelo WebSocket; só aparece ao recarregar/refazer a consulta.

### 6.6 Situação em produção

`POST /api/public/orders` não foi executado (proibido criar pedidos reais). Pelo código, qualquer item seria recusado na pré-validação `validate_items` → `Produto ... não encontrado`, pois `products`/`inventory` não têm linhas em `default`. Portanto, **hoje o site não consegue receber um pedido válido em produção**.

---

## 7. Integração com painel

- O painel usa a mesma tabela `orders` e o mesmo endpoint `GET /api/orders` (`orders.py`), filtrado por `ctx.tenant_id`.
- `admin-001` está no tenant `default`, então o painel do administrador exibe a base vazia. Os 5 pedidos existentes (todos `MANUAL`, `PENDING`) só aparecem para `lab_admin` (`gasflow_home_server_lab`).
- Pedido público, se criado, teria `source=WEB`, visível com o rótulo “Web” em `OrdersPage.tsx` (linha 204), e apareceria na lista padrão após refetch.
- **Não há fluxo paralelo de entidade**: pedidos públicos, manuais, WhatsApp e Agent usam `CreateOrderUseCase`/tabela `orders` (fontes distintas em `source`). O ponto de integração faltante é **tenant + evento realtime + ausência de E2E público→painel**.
- Detalhe do pedido (`OrderDetailPage.tsx`) oferece transições manuais `PENDING→CONFIRMED→PREPARING→DELIVERING→DELIVERED`, registro de pagamento e exibe itens/endereço/pagamento/status. Não há botão nessa tela para criar entrega a partir do pedido.

---

## 8. Integração com estoque

- **Criação do pedido:** valida `inventory.quantity >= quantity`; **não debita e não reserva**.
- **Confirmação do pedido (`CONFIRMED`):** **não mexe no estoque** (decisão registrada no código — “Decisão B3(a)”).
- **Conclusão da entrega (`DELIVERED`):** `delivery_persistence_repository._transition` → `_apply_delivery_stock_effect` → `inventory_repository.deliver_stock_atomic` (um commit; `quantity`, `quantity_full` -= qty; `quantity_empty` += qty; movimento `SALE` com `reference_type=DELIVERY`, idempotente por referência/produto/tipo). Também atualiza `driver_stock` (espelho).
- **Cancelamento pós-entrega (`CANCELLED` com `DELIVERED` no histórico):** `reverse_delivery_stock_atomic` devolve cheios (`RETURN`, idempotente).
- **Cancelamento antes da entrega:** não mexe no estoque (nada foi debitado).
- **Proteção de saldo negativo:** o `UPDATE` condicional impede débito abaixo de zero; porém a falha é capturada em `_transition` apenas com log — a entrega conclui sem débito, criando divergência silenciosa.
- **Isolamento por tenant:** `inventory` tem `tenant_id` e queries filtram; itens do pedido no débito filtram `tenant_id` (correção `335e40b`). `stock_movements` não tem coluna `tenant_id` no schema (unicidade por referência/produto/tipo é global) — sem impacto no fluxo single-company, mas relevante se multitenant passar a usar estoque.
- **Dados em produção:** só 4 linhas de inventário no tenant lab; **0 no `default`**. `stock_movements`: 9 movimentos lab. Não executei movimentação.
- **Entrega parcial / conciliação:** há endpoints de conciliação e ajustes no estoque; não há tratamento de entrega parcial no fluxo público.

---

## 9. Integração com Driver

- **Atribuição:** `PATCH /logistics/deliveries/{delivery_id}/assign` (`delivery_ops.py`) com bloqueio otimista por `version` e `UPDATE` condicional; duas atribuições concorrentes → só uma vence, outra recebe conflito (testes de autorização/persistência passaram). Há também `PATCH /orders/{codigo}/assign-driver`, mas ele só grava `delivery_driver_codigo` no pedido; **não cria `delivery_record`** e não é usado por nenhuma tela do frontend (só existe em `lib/api/hooks.ts`).
- **Entrada da entrega:** criada manualmente em `POST /logistics/deliveries` (`require_admin`), com checagem de duplicidade por varredura da lista (não atômica). Na tela `DeliveriesPage.tsx` o operador digita `ID do Pedido`, `Código do Cliente` e `Nome do Cliente`. **O pedido não gera entrega automaticamente e não há atalho no detalhe do pedido.**
- **Driver app:** endpoints `/driver/deliveries`, `/driver/deliveries/{id}/{accept|start|arrive|complete|fail}`, localização, prova; autenticação de motorista escopada por tenant e `driver_id` (`driver_self.py`, `driver_api.py`). Mobile tem fila offline persistente (`mobile/src/logic/offlineQueue.ts`, `containers/wired.tsx`), sincronização periódica e reconexão; testes mobile/backend existem.
- **Conclusão da entrega:** `POST .../complete` → `repo.complete_delivery` → debita estoque (best-effort). **Não altera `orders.status`.** Logo, após uma entrega concluída, o pedido no painel continua no status anterior e o acompanhamento público continua mostrando o status antigo, salvo ação manual do operador.
- **GPS/rotas:** ETA e otimização existem (`delivery_ops.py`, `test_tracking_eta.py` passou). OSRM é compose opcional e **não está rodando**; o relay (`relay/`) não está no compose de produção.
- **Produção:** 1 entregador sintético lab; 5 entregas lab; homologação física Android bloqueada (documentado: `adb devices` vazio).

---

## 10. Integração financeira

- **Formação do valor:** `subtotal` (itens congelados) + `delivery_fee` (0 no público) − `discount` (0) = `total`; decimal/quantizado.
- **Recebível:** criado automaticamente quando o pedido passa a `CONFIRMED` (`UpdateOrderStatusUseCase._criar_recebivel` → `CreateReceivableUseCase`), se `total > 0`; idempotente.
- **Pagamento manual:** `POST /finance/orders/{order_codigo}/payments` (`finance.py` → `RegisterPaymentUseCase`) cria `payments`, atualiza recebível (`PARTIAL`/`PAID`), movimenta `cash_movements`, grava `financial_ledger` e sincroniza `orders.payment_status` — em transação com lock. Estorno existe (`POST /finance/payments/{id}/refund`). Testes: `test_finance_p3.py`, `test_finance_period_report.py` passaram (total de 50 testes nesses arquivos + autorização/integração).
- **PIX/PSP:** existe geração de payload PIX, configuração e webhook assinado (`payments.py`, `psp_gateway.py`), mas **não há PSP contratado/configurado** e `pix_configs` está vazio.
- **Caixa:** abertura/fechamento, movimentos e saldo existem; **0 sessões de caixa** em produção.
- **Riscos observados:** pagamento exige pedido existente e recebível; não há baixa automática na entrega (o pagamento é registrado manualmente); a integração pedido→financeiro depende de transições manuais de status; sem `payment_methods` cadastrados o frontend usa lista fixa de métodos no pedido público.
- **Apoio oficial:** o fluxo manual de pagamento é suportado pelo sistema; não é obrigatório contratar PSP para lançar. A decisão (manual x PSP) é do proprietário.

---

## 11. Acompanhamento do cliente

- **Geração:** ao criar o pedido, `PublicOrderService` emite token opaco HMAC (`application/tracking/public_order_tracking.py`) com escopo dedicado, TTL padrão **7 dias** (máx. 30 dias), segredo `PUBLIC_ORDER_TRACKING_SECRET`/`_FILE` (com arquivo em produção no compose).
- **Consulta:** `POST /public/orders/track` (código de 6 dígitos + telefone) e `POST /public/orders/track-by-token` (token no corpo). Código+telefone errado devolve a mesma resposta 404 (não confirma existência).
- **Privacidade:** resposta mínima (`order_codigo`, `status`, `payment_status`, `total`, `created_at`, `updated_at`); sem PII/endereço/telefone; token não vai em URL de API.
- **Rate limit:** 30 consultas/IP/15 min e 20 consultas por pedido/hora (testado).
- **Atualização:** o status lido é **`orders.status`**, que depende de alteração manual no painel. Como a conclusão da entrega não sincroniza o pedido, o cliente pode ver “Em entrega” mesmo após a entrega concluída.
- **Produção:** não há pedido no tenant `default`; logo, não há acompanhamento comprovado com dado real. O endpoint responde (testes isolados verdes); em produção, `track` para pedido inexistente devolve 404.

---

## 12. WhatsApp e Agent

### 12.1 WhatsApp (Baileys preservado)

- Serviço Node/Baileys (`whatsapp/`) healthy no compose; backend usa `WHATSAPP_SERVICE_URL`/`WHATSAPP_SERVICE_KEY`.
- Implementação Python: recebimento via gateway, conversa/draft, IA com tool `create_order` (o pedido criado via WhatsApp usa `CreateOrderUseCase` e publica `ORDER_CREATED`), consulta de pedido, notificações/automações, retenção LGPD, limite de taxa e reconexão.
- **Estado operacional em produção:** contas `whatsapp_accounts` em `default` são legadas (`primary`, `secondary`), **sem telefone**; volume `baileys_auth` **vazio** (sem sessão pareada); `whatsapp_messages=0`; `whatsapp_conversations=0`; logs recentes só mostram `api.started`, `service-credentials.missing` para `secondary`, sem atividade de sessão. **Não está pareado nem homologado com número real.**
- Site: `GET /public/contact/info` devolve `whatsapp_url: null` (variável de env de contato não configurada) → o botão “Falar pelo WhatsApp” não aparece em `/atendimento`.
- Classificação por recurso: recebimento/identificação/criação de pedido/notificações → **implementado e testado em isolado**; pareamento/sessão/QR e envio real → **pendente de credencial/dispositivo e homologação**; operação real → **não**.

### 12.2 Agent de integração

- Código TypeScript em `agent/src` (detector, fetcher, normalizer, runner, cliente GasFlow), autenticação por credencial de serviço com lease curto (`GET /integrations/agent/credentials`, chave `AGENT_SERVICE_KEY`, escopo `integration.agent`), importação via `application/integrations/import_service.py` criando pedidos com `CreateOrderUseCase` e `source=INTEGRATION`.
- Produção: credencial `agent` ACTIVE em `default`; **0 integrações**, **0 pedidos importados**; agent não roda como container no compose (execução externa/manual). Homologação isolada anterior: 47/47 com integração Basic e pedido `AGT-*` importado — **não é homologação de produção**.
- Classificação: implementado e testado; **homologado apenas em ambiente isolado**; operacional em produção **não**; falta credencial/origem real e decisão de operação.

---

## 13. Segurança

| Controle | Evidência / estado |
|---|---|
| Autenticação | Login com bcrypt; `admin-001` só no `default` (memberships reduzidas no ciclo anterior); sessões/tokens; rate limit de login 5/5 min |
| Autorização | Role ADMIN/OPERATOR/DRIVER/CUSTOMER; `require_role`, `require_driver`; Driver escopado a `ctx.tenant_id` + `ctx.driver_id` (testes `test_driver_api.py`, `test_driver_self_actions.py`) |
| Tokens públicos | Acompanhamento de pedido com HMAC escopo dedicado e TTL 7 dias; link de rastreio de entregador com HMAC, revogação por epoch (401/410), sem PII (`public_tracking.py`, `test_public_tracking.py`) |
| Credencial de serviço | `service_credentials` com hash; `GET /integrations/agent/credentials` valida chave e devolve lease curto com `no-store` (validado no ciclo anterior) |
| Criptografia de `auth_config` | `backend/app/core/credential_cipher.py`, chave `INTEGRATION_AUTH_CONFIG_KEY` (env, base64 32 bytes); API não devolve credencial |
| Rate limit | Redis em produção (`RATE_LIMIT_MODE=redis`); middleware global + limites dedicados no catálogo (60/min/IP), pedidos (5/telefone/h, 15/IP/h), acompanhamento, contato e login |
| Honeypot e LGPD | Obrigatórios em pedido e contato; `LGPD_PRIVACY_NOTICE_ACK` versionado sem PII |
| CORS | `CORS_ORIGINS` + origens de signup; métodos e headers restritos |
| Headers | Caddy/nginx aplicam CSP, HSTS, X-Frame-Options, X-Content-Type-Options, Referrer-Policy, Permissions-Policy (cabeçalhos observados nos GETs) |
| Segredos no Git | `.env` e `.env.*` ignorados (`git check-ignore` confirmou); nenhum valor secreto impresso ou versionado |
| Exposição de dados pessoais | Respostas públicas sem PII; itens/detalhes de pedido só autenticados; isolamento por tenant nos repositórios (TenantMixin fail-closed) |
| Frontend | `publicApi.ts` usa `fetch` sem token; bundle público não recebe credenciais operacionais; variáveis `VITE_*` só de URL/sessão (`VITE_API_BASE_URL`, `VITE_API_URL`, `VITE_SESSION_COOKIE_MODE`) |
| Ponto de atenção | `paymentMethod` livre no pedido público; `stock_movements` sem `tenant_id`; falha de estoque na entrega é silenciosa (log) |

---

## 14. Testes e homologações existentes

### 14.1 Executados nesta auditoria (ambiente isolado de teste; nenhum toque em produção)

| Comando (em `backend/`, Python 3.14.6) | Resultado |
|---|---|
| `pytest tests/test_public_catalog.py tests/test_public_orders.py tests/test_public_contact.py tests/test_order_status_patch.py tests/test_delivery_debit.py tests/test_driver_self_actions.py tests/test_finance_period_report.py tests/test_inventory.py -q` | 91 passed, 7 failed (todos em `test_order_status_patch.py`, por colisão de fixture de código de produto não numérico `PB4E30` ao rodar em conjunto) |
| `pytest tests/test_order_status_patch.py -q` (isolado) | **8 passed** |
| `pytest tests/test_inventory_full_empty.py tests/test_order_status_patch.py -q` | **15 passed** |
| `pytest tests/test_integration_dataflow.py tests/test_driver_api.py tests/test_delivery_persistence.py tests/test_tracking_eta.py -q` | **196 passed** |
| `pytest tests/test_public_tracking.py tests/test_finance_p3.py tests/test_integrations.py tests/test_delivery_authorization.py -q` | **71 passed** |
| `npx vitest run src/features/public/__tests__/publicPages.test.tsx` (em `frontend/`) | **14 passed** (1 arquivo) |

Observação: a falha em conjunto de `test_order_status_patch.py` não se reproduziu isoladamente nem com `test_inventory_full_empty.py`; fica registrada como risco de isolamento/ordem de testes na suíte, não como falha funcional confirmada.

### 14.2 Onde cada fluxo foi comprovado

| Fluxo | Unitário | Integração | Isolado/CI | Home Server | URL pública | Operação real |
|---|---|---|---|---|---|---|
| Catálogo (código) | Sim | Sim | Sim (CI `66f3345` verde) | Sim, mas `[]` | Sim, mas `[]` | **Não** |
| Criação de pedido público | Sim | Sim | Sim (testes; E2E interno não cobre o público) | Não testado (seria recusado) | POST não executado | **Não** |
| Idempotência | Sim | Sim | Sim | Não | Não | **Não** |
| Acompanhamento | Sim | Sim | Sim | Sem pedido no `default` | Não executado | **Não** |
| Permissões/Driver | Sim | Sim | Sim | Login admin validado em ciclo anterior | Rota atrás de auth | **Não** (sem device) |
| Estoque | Sim | Sim | Sim | Dados lab | — | **Não** |
| Transições de pedido | Sim | Sim | Sim | Dados lab | — | **Não** |
| Agent | Sim (31) | Sim | Sim + homologação isolada 47/47 anterior | 0 integrações | — | **Não** |
| Financeiro | Sim | Sim | Sim | 0 lançamentos | — | **Não** |
| Playwright E2E (CI) | — | — | Sim (9 specs internos; sem spec público) | Não executado local | Não cobre site público | **Não** |

CI no commit `66f3345` (`origin/main`): CI, E2E e Build & Push em `success` (runs `51096230745`, `51096230880`, `51096230696`). Os commits locais `56162fc` e `a94d422` ainda não têm runs próprios.

---

## 15. Lacunas por prioridade

### P0 — Bloqueia o recebimento de pedidos

| # | Lacuna | Evidência | Critério objetivo de conclusão |
|---|---|---|---|
| P0-1 | Tenant `default` sem produtos/estoque; catálogo público retorna `[]` | `products` 0 linhas em `default`; `GET /api/public/catalog/products` → `[]` | `GET` público retornar ao menos 1 produto ativo real com preço e `disponivel: true`; P13/P45/água cadastrados no `default` com dados oficiais do dono |
| P0-2 | Sem estoque no `default`, `POST /public/orders` é recusado | `inventory` 0 linhas em `default`; `CreateOrderUseCase._build_item` valida `inventory.quantity` | Lançar saldo inicial real; teste controlado de pedido na URL pública retornando 201 e código de 6 dígitos |
| P0-3 | Admin `default` opera base vazia; dados reais/lab separados por tenant | `admin-001` em `default`; pedidos/clientes lab em `gasflow_home_server_lab` | Decisão formal do tenant oficial (`default`) e base operacional visível no login do dono |
| P0-4 | `paymentMethod` público não é validado contra métodos habilitados | `public_orders.py` aceita string livre; `payment_methods` 0 linhas | Validar contra `payment_methods` ativos do tenant ou restringir a lista aprovada |

### P1 — Bloqueia a operação completa

| # | Lacuna | Evidência | Critério de conclusão |
|---|---|---|---|
| P1-1 | Conclusão/falha/cancelamento de entrega não atualiza `orders.status` | `delivery_persistence_repository._transition` não toca `orders`; nenhuma chamada a `atualizar_status` no fluxo de entrega | Transição da entrega refletir no pedido (`DELIVERED`/tratativa de falha) com teste de integração; acompanhamento público mostra o status novo |
| P1-2 | Pedido público não publica `order.created`; painel não atualiza em tempo real | `public_order_service.py` e `public_orders.py` sem `publish_order_event`; `realtime.ts` escuta `order.*` | Publicar evento no handler público; teste/invalidação da lista de pedidos |
| P1-3 | Entrega não nasce do pedido; operador digita IDs à mão; sem vínculo no detalhe do pedido | `DeliveriesPage.tsx` campos livres; `POST /logistics/deliveries`; `orders/{codigo}/assign-driver` não cria entrega | Ação única “Criar entrega”/“Atribuir entregador” a partir do pedido, com cliente/endereço preenchidos do pedido |
| P1-4 | Falha de débito de estoque na entrega é silenciosa; sem reserva no pedido | `_transition` captura exceção só com log; `CreateOrderUseCase` não reserva | Falha de estoque tratada (bloquear/reverter com alerta) e decisão sobre reserva/controle de saldo |
| P1-5 | Taxa de entrega, área de atendimento, pedido mínimo e horário não existem | Nenhuma regra no backend; `delivery_fee` público sempre 0 | Decisão do dono e implementação validada no backend (não só UI) |
| P1-6 | Financeiro sem dados/configuração e sem baixa automática | `payment_methods=0`, `pix_configs=0`, `payments=0`, `receivables=0`; recebível só no `CONFIRMED` manual | Definir manual x PSP; cadastrar métodos; homologar pedido→recebível→pagamento→caixa |
| P1-7 | Driver sem homologação real; relay/OSRM fora do compose | `delivery_drivers`=1 lab; `adb` vazio (doc); sem containers relay/osrm | Homologar em dispositivo físico com pedido de teste isolado |
| P1-8 | WhatsApp não pareado; contato sem canal | `baileys_auth` vazio; `whatsapp_accounts` sem telefone; `whatsapp_url: null` | Parear número autorizado e homologar envio/recebimento; configurar URL de contato |

### P2 — Importante para experiência/eficiência

- Imagem/descrição/unidade/variantes no catálogo (hoje inexistentes no schema) — decidir e implementar se o dono quiser.
- Notificações de status por WhatsApp/e-mail ao cliente.
- Acompanhamento mostrar etapas da entrega (depende de P1-1) e linha do tempo.
- E2E Playwright cobrindo o site público → pedido → painel (hoje não existe spec público).
- Falha em conjunto de `test_order_status_patch.py` na suíte (isolamento de teste).
- Observabilidade/alerta para falha de débito de estoque e para catálogo vazio.

### P3 — Evoluções futuras

- PSP/PIX online integrado (se o dono quiser pagamento automático).
- OSRM/roteirização própria e relay dedicado.
- Agent de importação operando continuamente em produção.
- Melhorias de SEO/analytics da homepage.

---

## 16. Dependências de credenciais e informações do proprietário

| Dependência | Quem fornece | Bloqueia qual item |
|---|---|---|
| Lista oficial de produtos, códigos, categoria, preço, cartão 1x/2x, descrição, imagem, unidade | Proprietário | P0-1, P0-2 |
| Estoque inicial real por produto (cheios/vazios) | Proprietário | P0-2, P1-4 |
| Confirmação do tenant oficial e destino dos dados de laboratório | Proprietário | P0-3 |
| Regras comerciais: área de atendimento, taxa, pedido mínimo, horário, formas de pagamento aceitas | Proprietário | P0-4, P1-5 |
| Decisão pagamento manual x PSP; se PSP, credenciais do provedor | Proprietário | P1-6, P3 |
| Número de WhatsApp autorizado + dispositivo para QR/pareamento; URL de contato | Proprietário | P1-8, P2 |
| Credencial de origem da integração (site de revenda/fornecedor) | Proprietário/parceiro | Agent em produção (P3/CINZA) |
| Dispositivo Android para homologação do Driver; decisão relay/OSRM | Proprietário/operação | P1-7 |
| Acesso ao Zrok/interstitial: navegador externo mostra interstitial padrão; testes automatizados usam header `skip_zrok_interstitial: 1` | — | não é bloqueio funcional |

Nenhuma credencial foi inventada, habilitada ou impressa nesta auditoria.

---

## 17. Sequência recomendada de implementação (sem reescrever o que existe)

1. **Decidir o tenant oficial (`default`) e cadastrar o catálogo real** (produtos ativos, preços, cartão se houver) via API/painel no tenant `default`. Validar `GET /api/public/catalog/products` com produtos reais.
2. **Lançar estoque inicial real** no tenant `default` (entradas de inventário). Validar catálogo com `disponivel: true`.
3. **Validar `paymentMethod`** contra `payment_methods` (ou lista aprovada) e cadastrar os métodos reais no tenant `default`.
4. **Teste controlado em cópia/ambiente isolado** do fluxo público completo (criar pedido, conferir painel, idempotência, LGPD, acompanhamento). Só depois, com autorização explícita, repetir um pedido controlado na URL pública e cancelar em seguida.
5. **Ligar o realtime**: publicar `ORDER_CREATED` no `POST /public/orders`.
6. **Unificar pedido ↔ entrega**: ação “Criar entrega/Atribuir” a partir do detalhe do pedido e sincronização de status entrega → pedido (conclusão, falha, cancelamento), refletindo no acompanhamento público.
7. **Endurecer estoque**: decisão sobre reserva/baixa e tratamento de falha de débito na entrega (sem log silencioso).
8. **Definir e implementar regras comerciais** (taxa, área, pedido mínimo, horário) com validação no backend.
9. **Decidir financeiro**: manter registro manual (já suportado) ou contratar PSP; homologar recebível → pagamento → caixa → relatório usando os pedidos reais do site.
10. **Homologar Driver em dispositivo físico** e decidir relay/OSRM.
11. **Parear WhatsApp** com número autorizado e configurar canal de contato do site; homologar mensagens controladas.
12. **Ativar Agent** com integração/credencial reais, se o negócio precisar de importação contínua.
13. **Fechar lacunas P2** (E2E público, imagens/descrição do catálogo, notificações, alertas).

---

## 18. Respostas objetivas (A–J)

**A. O site já está conectado ao sistema real ou ainda é majoritariamente uma interface pública independente?**  
O código do site é real e conectado ao backend/PostgreSQL (sem mocks). Porém, operacionalmente, hoje ele é uma interface pública **sem dados reais**: o tenant `default` está vazio e o site retorna catálogo vazio. Não é independente em código; está desconectado em **dados e homologação de produção**.

**B. O catálogo utiliza os produtos, preços e disponibilidade do banco operacional?**  
Consulta o banco operacional (PostgreSQL), tenant `default`, com preços e disponibilidade de `products`/`inventory`. Resultado atual: **0 produtos**, porque os únicos produtos existentes (6 linhas sintéticas, 2 SKUs repetidos) estão no tenant `gasflow_home_server_lab`. P13 e água 20L existem só como item de laboratório; **P45 não existe em nenhum tenant**.

**C. Um pedido criado pelo site chega corretamente ao painel?**  
Pelo código, sim: grava `orders`/`order_items`/`clients` no tenant `default` com `source=WEB`, mesma entidade e mesmo endpoint do painel. Em produção, **não**: o pedido é recusado antes por falta de produto/estoque no `default`, e o admin `default` vê a base vazia. Também não há evento realtime no pedido público, então o painel só o veria ao recarregar.

**D. Esse pedido pode percorrer o fluxo até entrega, estoque e financeiro?**  
Somente com intervenção manual e há quebras: pedido → confirmação manual (gera recebível) → criação manual de entrega (digitando IDs) → atribuição → Driver conclui (debita estoque best-effort) — mas **a conclusão não muda o status do pedido**, e o financeiro depende de registro manual de pagamento (não há métodos/PSP configurados). Não é um fluxo encadeado automaticamente.

**E. O cliente consegue acompanhar a atualização do pedido?**  
A consulta pública funciona e é segura (código+telefone ou token HMAC, resposta mínima sem PII, rate limit). Mas o status exibido é `orders.status`, que só muda por ação manual do operador; a conclusão da entrega não é refletida. Sem pedido no `default`, não há acompanhamento real para comprovar.

**F. O que está funcionando em produção de verdade?**  
Site institucional e rotas públicas no ar (HTTP 200, bundle novo, homepage/login separados), backend/PostgreSQL/Redis/Caddy/WhatsApp container healthy, health 200, login admin funcionando no `default`, segurança de borda (headers, rate limit Redis), endpoints públicos respondendo (catálogo `[]`, contato `info` com aviso v1.0). Não há pedido, pagamento, mensagem, integração ou homologação operacional real registrados no tenant `default`.

**G. Quais são as pendências que impedem o lançamento?**  
P0: catálogo real inexistente no `default`, estoque zero no `default`, base/admin desalinhados de tenant e validação de forma de pagamento. P1: sincronizar entrega→pedido (status/acompanhamento), realtime do pedido público, criar entrega a partir do pedido, tratar falha de estoque/reserva, regras comerciais (taxa/área/horário/mínimo), configurar financeiro/pagamentos, homologar Driver físico e parear WhatsApp.

**H. Qual é a menor sequência de trabalho para conectar tudo sem reescrever o que já existe?**  
Cadastrar catálogo+estoque reais no `default` (reaproveitando `/products` e `/inventory`), validar `payment_methods`, testar o fluxo público em cópia isolada e depois controlado em produção, publicar evento `ORDER_CREATED`, encadear entrega↔pedido (criação a partir do pedido + sync de status), endurecer estoque, decidir regras comerciais e financeiro, homologar Driver/WhatsApp. Todas as peças de domínio e os casos de uso já existem e foram testados isoladamente.

**I. Quais dados comerciais ou decisões ainda precisam ser fornecidos pelo proprietário?**  
Produtos oficiais (incluindo P13, P45, água 20 L), preços/cartão, estoque inicial, descrição/imagem/unidade (não existem no schema), tenant oficial, regras de entrega (área, taxa, mínimo, horário), formas de pagamento e decisão manual x PSP, número/URL de WhatsApp, credencial de integração do Agent e decisão relay/OSRM.

**J. Qual percentual de integração pode ser comprovado, separado por módulo?**  
Com a metodologia de 5 critérios da seção 4: Homepage 100%; Catálogo 50%; Painel 50%; WhatsApp 30%; Preços, Disponibilidade, Pedido público, Cliente, Estoque, Entrega, Driver, Financeiro, Relatórios, Acompanhamento, Agent e Pagamentos 40% cada (média simples 44,4%, sem valor de prontidão). Nenhum módulo operacional atingiu os critérios de produção (C3/C4/C5) por causa do tenant `default` vazio e da ausência de homologação real.

---

### Anexo — arquivos e evidências principais

- Frontend público: `frontend/src/features/public/PublicCatalogPage.tsx`, `PublicOrderPage.tsx`, `PublicTrackPage.tsx`, `PublicContactPage.tsx`, `PublicHomePage.tsx`, `PublicLayout.tsx`, `publicApi.ts`; teste `frontend/src/features/public/__tests__/publicPages.test.tsx`.
- Backend público: `backend/app/presentation/api/public_catalog.py`, `public_orders.py`, `public_contact.py`, `public_tracking.py`; `backend/app/application/order/public_order_service.py`; `backend/app/application/order/use_cases.py`; `backend/app/application/tracking/public_order_tracking.py`.
- Estoque/entrega: `backend/app/infrastructure/repositories/inventory_repository.py` (`deliver_stock_atomic`, `reverse_delivery_stock_atomic`), `delivery_persistence_repository.py` (`_transition`, `_apply_delivery_stock_effect`, `assign_delivery`).
- Painel/financeiro/driver: `backend/app/presentation/api/orders.py`, `backend/app/presentation/api/finance/finance.py`, `backend/app/application/financial/use_cases.py`, `backend/app/presentation/api/logistics/delivery_ops.py`, `driver_self.py`, `driver_api.py`; `frontend/src/features/orders/OrderDetailPage.tsx`, `frontend/src/features/deliveries/DeliveriesPage.tsx`.
- WhatsApp/Agent: `backend/app/application/whatsapp/gateway.py`, `backend/app/application/integrations/import_service.py`, `agent/src/*`, `backend/app/core/credential_cipher.py`.
- Relatórios anteriores: `docs/reports/GASFLOW_MASTER_STATUS.md`, `docs/reports/GASFLOW_RELEASE_READINESS.md`, `docs/reports/GASFLOW_PUBLIC_ROUTING_FIX_2026-12-22.md`.
- Testes isolados executados nesta auditoria e resultados na seção 14.
