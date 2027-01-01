# APIs e Contratos

## Superfícies

O backend expõe a mesma lógica em três montagens (compatibilidade histórica):

| Prefixo | Origem | Uso |
|---|---|---|
| `/` (raiz) | `main.py` ~L351–391 | Clientes antigos / Desktop |
| `/api/v1` | `api/v1/router.py` | Contrato versionado atual |
| `/api` | `main.py` ~L463 | Compatibilidade do painel |

Novos clientes devem usar `/api/v1`. Documentação interativa: `/docs`
(Swagger) e `/redoc`.

## Grupos de endpoints (evidência: `main.py` + routers)

| Grupo | Arquivo | Observações |
|---|---|---|
| Health | `core/health.py` | público, usado por probes |
| Auth | `core/auth.py` | login, refresh, logout, sessão |
| Clients | `clients.py`, `clients_extras.py` | CRUD + extras CRM |
| Orders | `orders.py` | CRUD + transições de status |
| Products | `catalog/products.py` | CRUD, código único |
| Inventory | `catalog/inventory.py` | movimentos, mínimos, snapshot |
| Finance | `finance/finance.py`, `payments.py`, `reports.py` | caixa, PIX, relatórios |
| Drivers/Delivery | `logistics/delivery.py`, `delivery_ops.py` | painel + operação |
| Driver API | `logistics/driver_api.py`, `driver_mobile_auth.py`, `driver_self.py` | app do entregador |
| Dispatch | `logistics/dispatch.py` | sugestão de despacho |
| WhatsApp | `whatsapp/accounts.py`, `gateway.py`, `contacts.py`, `automation.py`, `cloud_api.py` | serviço + Cloud API |
| AI | `ai.py` | chat, tools, sugestões |
| Audio | `audio.py` | transcrição/áudio |
| Automation | `automation.py`, `whatsapp/automation.py` | workflows e fila |
| Segmentation | `segmentation.py` | listas |
| Reorder | `reorder.py` | reposição |
| Coupons | `coupons.py` | promoções |
| Public | `public_signup.py`, `public_tracking.py`, `leads.py`, `public_catalog.py`, `public_orders.py`, `public_contact.py` | sem auth, rate-limited; catálogo/pedido/acompanhamento/atendimento do site |
| Purchase notes | `purchase_notes.py` | compras internas |
| Integrations | `integrations.py` | importação/sincronização |
| Settings/Admin | `core/settings.py`, `core/admin.py`, `core/guardian.py` | RBAC, auditoria |
| Mobile update | `mobile_version.py` | manifesto do APK |
| Realtime | WebSocket | eventos por tenant |

## Convenções de contrato

- JSON em `snake_case`.
- Datas em ISO-8601 com timezone.
- Erros: `{"detail": "..."}`; 401/403/422/429/503 com semântica HTTP correta.
- 429 inclui `Retry-After` (rate limit e anti-ban do WhatsApp).
- Paginação por `limit/offset` nos endpoints de listagem que a suportam.
- Escritas críticas aceitam chave de idempotência.

## Autenticação por tipo de cliente

| Cliente | Credencial | Renovação |
|---|---|---|
| Painel/Desktop | JWT de operador | refresh token (`operator_jwt_refresh_tokens`) |
| Driver PRO | JWT do entregador | refresh + QR pairing |
| WhatsApp/Agente | `X-GasFlow-Key` (serviço) | credencial rotacionável |
| Público | nenhuma | rate limit + honeypot |

Detalhe em [AUTH_AND_PERMISSIONS.md](AUTH_AND_PERMISSIONS.md).

## Endpoints públicos (sem auth, por design)

`POST /leads`, `POST /demo-request` (honeypot + validação), `GET /track/:token`
(rastreio por token opaco), `POST /public-signup`, `GET /health`,
`GET /mobile/version`, webhooks de provedores (validados por segredo/assinatura).

### Site institucional (Sprint 2.1)

Disponíveis sob os prefixos `/`, `/api` e `/api/v1` (sem auth; rate limit próprio):

- `GET /public/catalog/products`: lista apenas produtos ativos com campos públicos
  (`codigo`, `nome`, `tipo`, `preco`, `disponivel`, `cartao_habilitado`,
  `preco_cartao_1x`, `preco_cartao_2x`); sem dados internos.
- `POST /public/orders`: exige header `Idempotency-Key` (mín. 8 caracteres),
  `lgpdConsent: true` e honeypot `website` vazio; campos extras proibidos.
  Reutiliza `CreateOrderUseCase` (tenant `default`, `source=WEB`); cliente é
  resolvido/criado pelo telefone normalizado (nunca por `client_codigo`).
  Mesma chave + mesmo payload devolve o mesmo pedido (replay); payload divergente
  retorna 409; produto inativo/inexistente/sem estoque retorna 422. Resposta 201
  inclui `order_codigo`, status, totais, `tracking_token` e `tracking_expires_in`.
- `POST /public/orders/track`: `{orderCodigo, telefone}` → status mínimo do pedido
  + token de acompanhamento; 404 genérico sem distinguir o motivo.
- `POST /public/orders/track-by-token`: `{token}` → status mínimo do pedido
  (código, status, pagamento, total, datas; sem PII/endereço/telefone).
  Token HMAC opaco com escopo dedicado `public_order_tracking` e segredo
  `PUBLIC_ORDER_TRACKING_SECRET`/`_FILE` (não cruza com o rastreio de entregador).
- `GET /public/contact/info`: `{whatsapp_url, privacy_notice_version}`;
  `whatsapp_url` vem de `PUBLIC_CONTACT_WHATSAPP_URL` (apenas `https://`; vazio
  = `null`, nunca inventa número).
- `POST /public/contact`: `{name, email, phone?, message, lgpdConsent, website}`
  com honeypot e rate limit por e-mail/IP; persiste em `site_leads` e registra
  `LGPD_PRIVACY_NOTICE_ACK` versionado em auditoria (sem PII).

Frontend: site público em `/`, `/produtos`, `/pedir`, `/acompanhar`,
`/atendimento`; painel interno em `/app/*`, login em `/app/login`; superfície
administrativa em `/admin/*`. URLs internas antigas redirecionam para `/app/...`
preservando path, query e hash (exceto `/reports` e `/reports/heatmap`, que vão
para `/app/finance` e `/app/finance?secao=mapa-de-calor`).

## Contrato de atualização de versão

O store próprio do GasFlow expõe `GET /api/v1/system/version`,
`GET /api/v1/system/health`, `GET /api/v1/system/updates/check`,
`GET /api/v1/system/updates/manifest`, `GET /api/v1/system/updates/history` e
os arquivos estáticos em `/updates/*` (manifestos, `.sha256`, APK e
instalador). O contrato legado `GET /mobile/version` lê `mobile_version.json` e
devolve a versão publicada e o `download_url` do APK no mesmo store. Nenhum
cliente depende de GitHub Releases. Ver [AUTO_UPDATES.md](AUTO_UPDATES.md).

## Riscos de contrato

1. **Três prefixos** para o mesmo recurso → documentação e testes podem divergir.
2. **Rotas legadas** mantidas sem depreciação formal.
3. **Public endpoints** dependem do middleware global de rate limit; revisar
   quando o tráfego crescer.

Nenhum contrato pré-existente foi alterado ou removido; a Sprint 2.1 adicionou
apenas contratos públicos novos e os mapeou nos três prefixos existentes.

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## PIX / Pagamentos — atualização 2026-12-31

Rotas Python (`/payments`, RBAC `finance.*`):
- `GET /payments/methods`, `GET /payments/pix` (`finance.read`; não-admin recebe DTO mascarado).
- `POST /payments/pix`, `PATCH /payments/pix/{config_id}` (admin; validação de chave PIX na borda, 400).
- `POST /payments/pix/payload` (`finance.write`; BR Code estático conforme, resposta sem chave completa).
- `GET /payments/summary` (`finance.read`; rota corrigida para não ser sombreada por `/{payment_id}`).
- `GET /payments/`, `GET /payments/{payment_id}` (`finance.read`); `POST /payments/` (`finance.write`; método desabilitado → 400).
- `POST /payments/{payment_id}/confirm` (`finance.receive`); `cancel` (`finance.write`); `refund` (`finance.refund`; PIX/PSP → 409, estorno local só meios manuais).
- `POST /payments/webhook/pix`: HMAC `X-Pix-Signature`, corpo ≤64 KiB, `event_id`, `timestamp`, `txid`, `status`, `amount`, `currency=BRL`, `recipient_key`, `tenant_id` opcional; 503 sem secret, 401 assinatura, 413 corpo, 400 divergência/campo inválido, 200 confirma/duplicado/NOT_FOUND.

Contrato interno Rust `services/gasflow-pay-core` (`internal/v1`, `X-Internal-Token`, loopback/rede privada, **desligado**):
- `GET /internal/v1/health`
- `POST /internal/v1/brcode`, `POST /internal/v1/brcode/validate`
- `POST /internal/v1/payments` (idempotência), `GET /internal/v1/payments/{id}`
- `POST /internal/v1/payments/{id}/confirm|cancel|refund` (409 transição/estorno sem confirmação do provedor)
- `POST /internal/v1/webhooks/pix` (HMAC, timestamp, event_id, validações; 503/413/401/400)
