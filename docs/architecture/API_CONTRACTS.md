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
| Public | `public_signup.py`, `public_tracking.py`, `leads.py` | sem auth, rate-limited |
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

## Contrato de atualização de versão

`GET /mobile/version` lê `mobile_version.json` e devolve a versão publicada e o
`download_url` do APK. O desktop usa `latest.yml` do GitHub Releases. Ver
[AUTO_UPDATES.md](AUTO_UPDATES.md).

## Riscos de contrato

1. **Três prefixos** para o mesmo recurso → documentação e testes podem divergir.
2. **Rotas legadas** mantidas sem depreciação formal.
3. **Public endpoints** dependem do middleware global de rate limit; revisar
   quando o tráfego crescer.

Nenhum contrato foi alterado nesta missão.
