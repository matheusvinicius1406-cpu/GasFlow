# Módulos do GasFlow

Evidência: rotas em `backend/app/main.py` + `api/v1/router.py`, features em
`frontend/src/features`, permissões em `domain/security/models.py`.

---

## 1. Dashboard

- **Finalidade:** visão executiva do dia (pedidos, entregas, faturamento, alertas).
- **Público:** admin, gestor.
- **Permissões:** leitura dos recursos agregados; acesso por role.
- **Funcionalidades:** indicadores (`presentation/api/core/dashboard.py`), cards e gráficos (Recharts).
- **Regras:** números derivam de pedidos/pagamentos reais; não há cache materializado documentado.
- **Dados:** orders, payments, deliveries, inventory.
- **Limitações:** um único dashboard; sem filtro por período customizável documentado.
- **Planejado:** painel de marketing (novo).

## 2. Clientes e CRM

- **Finalidade:** cadastro único de cliente com código permanente, múltiplos telefones e endereço.
- **Público:** operador, gestor.
- **Permissões:** `customer.read/write/create`.
- **Funcionalidades:** CRUD, código permanente, import/export `.vcf`, sincronização de contatos do WhatsApp, enriquecimento por IA, organização/renomeação de contatos, geocoding (Nominatim/Overpass/IBGE com cache), segmentação.
- **Fluxo:** contato WhatsApp → sync → cliente com placeholders → enriquecimento → endereço válido.
- **Regras:** upsert idempotente por telefone; código do CRM nunca muda; nome só preenche placeholder; falha de IA é no-op.
- **Dados:** `clients`, `clients_extras`, `contact_jobs`, `geocode_cache`, `segmentation`.
- **Integrações:** serviço WhatsApp, geocoding, IA.
- **Limitações:** sem deduplicação fuzzy avançada documentada; enriquecimento depende de provedor de IA configurado.
- **Testes:** `test_contacts_*`, `test_crm*`, `test_contacts_vcf.py`.

## 3. Pedidos

- **Finalidade:** registrar e acompanhar pedidos do início à entrega.
- **Público:** operador, gestor, entregador (leitura).
- **Permissões:** `order.read/create/update/cancel`.
- **Funcionalidades:** CRUD, itens, transições de status, baixa de estoque na criação, vínculo com entrega e pagamento.
- **Fluxo:** `PENDING → CONFIRMED → PREPARING → DELIVERING → DELIVERED` (+ cancelamento).
- **Regras:** estoque baixado ao criar; cancelamento deve reverter estoque (teste `test_delivery_stock_reversal.py` cobre entrega).
- **Dados:** `orders`, `order_items`, `products`, `inventory`, `deliveries`, `payments`.
- **Limitações:** status de cancelamento/estorno precisa validação por caso de uso (ver testes).

## 4. Produtos

- **Finalidade:** catálogo de gás/água com preço e estoque.
- **Permissões:** `product.read/write/create`.
- **Funcionalidades:** CRUD, código único, tipo, preço, campos de cartão/pagamento.
- **Regras:** código único; produto inativo não deve entrar em pedido novo.
- **Dados:** `products`, `inventory`.

## 5. Estoque

- **Finalidade:** controlar saldo, mínimos e movimentos.
- **Permissões:** `inventory.read/adjust`.
- **Funcionalidades:** movimentos, mínimo por produto, snapshot diário automático, alerta de reposição.
- **Regras:** snapshot idempotente por dia; baixa por pedido; ajuste manual auditável.
- **Dados:** `inventory`, snapshot.
- **Limitações:** inventário cíclico/contagem física não documentado.

## 6. Entregas

- **Finalidade:** executar e acompanhar entregas, com rastreio.
- **Público:** operador, gestor, entregador.
- **Permissões:** `delivery.*` (entregador limitado a `read.assigned/accept/start/arrive/complete`).
- **Funcionalidades:** fila de entregas, atribuição, status, comprovante, heatmap, relatório, rastreio público por token, persistência de telemetria.
- **Regras:** entregador só vê o que é dele; comprovante obrigatório conforme fluxo; LGPD purge de localização em 90 dias.
- **Dados:** `deliveries`, `driver_locations`, `route_plans`, `orders`.
- **Integrações:** relay de rastreio, app Driver PRO.

## 7. Entregadores (gestão)

- **Finalidade:** cadastrar e gerenciar entregadores e sua carga.
- **Permissões:** gestão via role de gestor/admin; app via credencial própria.
- **Funcionalidades:** CRUD, credenciais do app, carga (`driver_stock`), vínculo por QR, despacho sugerido.
- **Regras:** credencial do entregador separada do usuário do painel.
- **Dados:** `deliveries` (cadastro), `driver_credentials`, `driver_stock`, `qr_challenges`.

## 8. Roteirização e despacho

- **Finalidade:** ordenar paradas e sugerir qual entregador despachar.
- **Funcionalidades:** otimização VRP/TSP com OR-Tools, scorer de despacho, OSRM opcional com circuit breaker.
- **Flags:** `DELIVERY_SMART_ROUTING_ENABLED=false`, `DELIVERY_SMART_DISPATCH_ENABLED=false`, `ROUTING_PROVIDER=haversine`.
- **Regras:** desligado → `/route/optimize` responde 409 e o cálculo inline é mantido.
- **Limitações:** qualidade depende do provedor de rotas; OSRM exige infra extra.
- **Testes:** `test_dispatch_scorer.py`, `docs/routing/osrm.md`.

## 9. Financeiro

- **Finalidade:** caixa, contas a receber, orçamentos, relatórios.
- **Permissões:** `finance.read/receive/refund/write`.
- **Funcionalidades:** cadeia Order→Payment→Receivable→Ledger, sessões de caixa com concorrência segura, budgets, relatórios salvos, relatório diário em PDF, PIX (BR Code).
- **Regras:** sessão de caixa por operador; valores em `Numeric`; fechamento com conferência.
- **Dados:** `financial_models`, `payments`, `cash_sessions`.
- **Integrações:** nenhuma adquirente; PIX é payload, não gateway.
- **Testes:** `test_cash_concurrency*`, `test_financial*`.

## 10. WhatsApp

- **Finalidade:** conectar a conta, sincronizar contatos, conversar e automatizar.
- **Público:** operador, gestor.
- **Permissões:** `whatsapp.read/send/takeover`, `conversation.*`.
- **Funcionalidades:** conexão por QR (Baileys), Cloud API oficial, contatos/CRM, listas, campanhas, automações, base de consentimento, proxy de 10 rotas, anti-ban (caps, cooldown, warmup, quiet hours).
- **Regras:** `OPTED_OUT/SUPPRESSED/BLOCKED` não recebem; consulta de status é fail-closed; 429 com `Retry-After`.
- **Dados:** `whatsapp_account_tenants`, serviço SQLite (`whatsapp/src/db.ts`).
- **Limitações:** canal não oficial sujeito a bloqueio; Cloud API cobre mensagens, não publicação social.
- **Testes:** `test_whatsapp*`, `whatsapp/tests`.

## 11. Automações e workflows

- **Finalidade:** reagir a eventos e executar ações (ex.: reativação de inativos).
- **Permissões:** `automation.read/pause`, `workflow.read/execute`.
- **Funcionalidades:** fila `PENDING` idempotente por cliente/dia, executor por poll (`AUTOMATION_POLL_SECONDS`) ou cron externo, templates com variáveis.
- **Regras:** idempotência; fail-closed em erro de consentimento.
- **Dados:** automações + fila.
- **Limitações:** sem editor visual de fluxo complexo documentado; gatilhos são os implementados.

## 12. Segmentos e listas

- **Finalidade:** agrupar clientes para campanha.
- **Permissões:** leitura/escrita conforme role.
- **Funcionalidades:** listas de segmentação, membership, base de envio.
- **Dados:** `segmentation`.

## 13. Reposição (reorder)

- **Finalidade:** sugerir reposição de estoque/produtos.
- **Funcionalidades:** rotas em `reorder.py`; tela `/reorder`.
- **Limitações:** regra de sugestão deve ser conferida no caso de uso antes de prometer automação de compra.

## 14. Promoções e cupons

- **Finalidade:** cupons, indicação e conversão.
- **Permissões:** `coupon.read/write`.
- **Funcionalidades:** cupons, limite de uso, token de convite/indicação (`coupons_referral_invite_token`).
- **Testes:** `test_coupons.py`, `test_coupon_offer_cap.py`.

## 15. Compras (notas internas)

- **Funcionalidade:** registrar notas de compra internas (`purchase_notes`).
- **Limitações:** não é integração fiscal/NF-e.

## 16. Rastreio

- **Finalidade:** cliente acompanhar a entrega.
- **Funcionalidades:** página pública `/track/:token`, estado de alertas, telemetria.
- **Regras:** token opaco; sem dados sensíveis além do necessário.
- **Dados:** tracking + `driver_locations`.

## 17. GasFlow AI

- **Finalidade:** assistente operacional (texto e áudio) com tools.
- **Permissões:** `ai.use`, `ai.configure`.
- **Funcionalidades:** chat, contexto, sugestão/correção de endereço, transcrição de áudio.
- **Regras:** IA propõe, operador confirma ações sensíveis.
- **Limitações:** sem orquestração assíncrona, sem avaliação de qualidade, sem limite de custo por tenant documentado.

## 18. Administração

- **Finalidade:** usuários, roles, auditoria.
- **Permissões:** `user.*`, `admin.*`.
- **Funcionalidades:** CRUD de usuários, catálogo de roles, auditoria before/after, convites.
- **Regras:** apenas admin gerencia permissões; auditoria imutável na prática (append).

## 19. Configurações

- **Finalidade:** parametrizar o sistema por tenant.
- **Permissões:** `settings.read/write`.
- **Funcionalidades:** WhatsApp (reativação/templates), IA, impressão, integrações.

## 20. Público (site, leads, cadastro)

- **Funcionalidades:** `POST /leads`, `/demo-request`, `/public-signup`, rastreio.
- **Regras:** honeypot, validação de e-mail, rate limit, sem auth por design.
- **Limitações:** leads **não** são enviados por e-mail (só persistem).

## 21. Integrações

- **Funcionalidades:** importação de pedidos de sites de revenda, logs de sincronização (`integrations_imported_orders_sync_logs`).
- **Permissões:** `integration.read/write`.
- **Limitações:** escopo restrito ao que está em `integrations.py`; não é hub genérico.

## 22. App do Entregador (funcional)

- **Funcionalidades:** login, rota do dia, iniciar/chegar/concluir, comprovante, localização em background, fila offline, auto-update.
- **Regras:** operação sem rede enfileira e sincroniza depois.
- **Limitações:** Android apenas.

---

## Lacunas funcionais transversais

1. **Marketing/redes sociais/ads:** não existe (ver [marketing/AUDIT.md](../marketing/AUDIT.md)).
2. **Relatórios gerenciais além do financeiro:** parciais.
3. **Notificações ao cliente fora do WhatsApp:** não há SMS/e-mail.
4. **Multiempresa com troca de tenant pelo usuário:** não implementado nesta fase.
