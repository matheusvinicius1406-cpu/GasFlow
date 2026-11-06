# CRM completo: endereços, tags, VIP e preço por segmento

Migração: `c9e1f3b5d7a8_crm_extras` (aditiva). Rotas: prefixo `/crm`.
Testes: `backend/tests/test_crm_extras.py` (22 casos).

O prefixo `/crm` é deliberado: o router de clientes já registra
`GET /clients/{codigo}`, então `GET /clients/tags` colidiria com ele e o
resultado dependeria da ordem de import — bug silencioso e difícil de achar.

---

## 1. Endereços alternativos (§9.1)

`client_addresses` — um principal e N alternativos por cliente.

| Campo | Regra |
|---|---|
| `is_primary` | No máximo um por cliente; o primeiro criado vira principal |
| `ativo` | Desativação é *soft* (pedidos antigos referenciam o endereço em snapshot) |
| `tenant_id` + `client_id` | Índice composto; toda consulta filtra por tenant |

Comportamentos garantidos:

- criar com `is_primary: true` rebaixa o anterior;
- `POST /crm/clients/{codigo}/addresses/{id}/primary` troca o principal;
- desativar o principal **promove o próximo ativo** (não existe cliente com
  endereços e sem principal);
- `PATCH`/`DELETE` validam que o endereço pertence àquele cliente **e** àquele
  tenant (id adivinhado não altera nada).

### Snapshot em pedidos

`orders.address_snapshot` já existia e continua sendo preenchido na criação do
pedido. Alterar o cadastro depois **não** muda pedidos históricos.

### Compatibilidade

A migração copia o endereço atual de `clients` para
`client_addresses(is_primary=1)` de forma idempotente (só para quem ainda não
tem principal). As colunas antigas de `clients` continuam existindo — o pedido e
vários relatórios as leem.

**Endpoints**

```
GET    /crm/clients/{codigo}/addresses
POST   /crm/clients/{codigo}/addresses
PATCH  /crm/clients/{codigo}/addresses/{id}
DELETE /crm/clients/{codigo}/addresses/{id}
POST   /crm/clients/{codigo}/addresses/{id}/primary
```

---

## 2. Tags manuais (§9.2)

`client_tags` + `client_tag_links`.

- unicidade por `(tenant_id, nome_normalizado)` — `nome_normalizado` é
  minúsculas com espaços colapsados, então `VIP`, `vip` e `  Vip ` são a mesma
  tag; o nome de exibição original é preservado;
- arquivamento é *soft*: o histórico de "quem tinha esta tag" não se perde;
- atribuição é **idempotente** (reatribuir não duplica nem falha);
- tag arquivada não pode ser atribuída.

### Tags ≠ segmentos

Segmento (`segmentation.py`) é **derivado de dados** — pedidos, frequência,
regras. Tag é **decisão do operador**. Misturar os dois faria uma regra
recriar/apagar uma decisão humana. Os dois recursos coexistem.

**Endpoints**

```
GET    /crm/tags                       ?include_archived=
POST   /crm/tags
PATCH  /crm/tags/{id}
POST   /crm/tags/{id}/archive          ?archived=true|false
GET    /crm/tags/{id}/clients
GET    /crm/clients/{codigo}/tags
PUT    /crm/clients/{codigo}/tags/{tag_id}
DELETE /crm/clients/{codigo}/tags/{tag_id}
```

---

## 3. VIP (§9.3)

Campos em `clients`: `is_vip`, `vip_since`, `vip_note`. Histórico em
`client_vip_history` (append-only: `de_vip`, `para_vip`, `note`,
`actor_user_id`, `created_at`).

- "Por que este cliente é VIP?" tem resposta auditável;
- retirar o VIP não apaga a decisão anterior;
- alteração **sem** mudança de valor não gera linha nova (evita poluir a
  auditoria), mas a nota é atualizada;
- exige permissão `customer.write`.

> **Nota de escopo:** o requisito é "não permita que qualquer usuário altere VIP
> sem permissão", e `customer.write` satisfaz isso. Uma permissão `customer.vip`
> dedicada exigiria semear o RBAC **global** (`auth_roles`/`permissions` não têm
> tenant por design — SEC-01B) e mudaria o quadro de permissões de todas as
> instalações por um recurso novo. Fica como evolução P3, não como omissão.

**Endpoints**

```
GET /crm/clients/{codigo}/vip      (inclui histórico)
PUT /crm/clients/{codigo}/vip
```

---

## 4. Preço por segmento (§9.4)

`product_segment_prices` guarda **exceções** ao preço padrão do produto.

- chave `(tenant_id, product_codigo, segmento)` — busca exata;
- **sem herança**: preço de `RESTAURANT` nunca se aplica a `CONSUMER`;
- resolvido no **backend**, na criação do pedido, a partir de `clients.tipo` —
  o corpo da requisição **não** escolhe preço nem segmento;
- congelado em `order_items.unit_price`: mudar a tabela depois não altera
  pedido já registrado;
- sem linha para o par → preço padrão do produto (comportamento anterior).

Implementação: `CreateOrderUseCase._unit_price(product, segment)`, alimentado
por `SQLAlchemySegmentPriceRepository.price_for()`. O repositório é opcional no
construtor, então chamadores antigos (importação em lote, ferramentas de IA)
continuam funcionando com o preço padrão.

**Endpoints**

```
GET    /crm/segment-prices             ?product_codigo=
PUT    /crm/segment-prices
DELETE /crm/segment-prices/{product_codigo}/{segmento}
```

---

## 5. Customer 360

O endpoint existente consolida cadastro, pedidos, pagamentos e recebíveis.
Endereços, tags e VIP agora estão disponíveis nas rotas acima e podem ser
compostos pelo frontend. Os dados continuam isolados por tenant em todas as
consultas (`SQLAlchemyClientRepository(db, ctx.tenant_id)` e afins).
