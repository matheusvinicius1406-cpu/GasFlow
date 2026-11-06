# WhatsApp isolado por empresa (P0 multiempresa)

**Status:** implementado e coberto por testes automatizados.
**Validação em ambiente real (pareamento/envio):** pendente — depende de número
de teste e do Home Server em execução.

---

## 1. O problema

O gateway WhatsApp autenticava no backend com **uma** chave global
(`WHATSAPP_SERVICE_KEY`, aceitando também o legado `MARCOS_GAS_API_KEY`), e
`app/presentation/dependencies.py` traduzia essa chave em um contexto fixo:

```python
TenantContext(tenant_id="default", role=SystemRole.SYSTEM, ...)
```

Dois efeitos reais, ambos silenciosos:

| # | Efeito | Consequência |
|---|---|---|
| 1 | Contatos e conversas de **qualquer** número eram gravados em `tenant_id="default"` | Em deploy com mais de uma empresa, o dado de uma aparecia no CRM da outra |
| 2 | A identidade de serviço era `SYSTEM`, que `is_platform_admin()` trata como escopo de plataforma | O gateway podia administrar tenants e configuração global |

Nenhum erro era emitido: o contato "sincronizava com sucesso", só no CRM errado.

---

## 2. O modelo

```
Tenant → WhatsAppAccount → GatewaySession → Contact/Conversation
```

A autoridade sobre "de quem é esta conta" fica no **banco do backend**, em
`whatsapp_accounts`, porque tenant é um conceito que só o backend possui. O
gateway (Node) conhece sessões, não empresas.

| Coluna | Papel |
|---|---|
| `account_id` | Identificador da sessão no gateway. **Único globalmente** — é o que torna a resolução conta → tenant inequívoca |
| `tenant_id` | Empresa proprietária |
| `key_hash` | SHA-256 da credencial da conta (a chave em claro nunca é gravada) |
| `key_prefix` | 12 primeiros caracteres, para o operador identificar a chave sem expô-la |
| `status` | `ACTIVE` / `REVOKED` — revogação tem efeito imediato |
| `phone_number` | Número pareado (informativo; **não autoriza nada**) |

### Contrato gateway → backend

```http
X-GasFlow-Account: <account_id>
X-GasFlow-Key:     <segredo da conta>
```

O backend resolve a conta, valida o hash em tempo constante e deriva o
`tenant_id` **da linha**. `account_id` sozinho não autoriza nada.

### Regras que o código garante

1. **O cliente nunca escolhe o tenant.** Um `tenant_id` no corpo é ignorado.
2. **`account_id` não é autorização.** A credencial fixa a conta; divergir dela
   no corpo resulta em `403` (`validate_account_scope`).
3. **Fail-closed.** Conta inexistente, revogada, credencial errada ou
   credencial incompleta → `401`. Não existe degradação para "usuário anônimo".
4. **Identidade de serviço não é plataforma.** `SystemRole.SERVICE` tem conjunto
   de permissões vazio e `is_platform_admin()` retorna `False` para ela —
   inclusive quando o tenant é o de bootstrap.

---

## 3. Rotas protegidas

Todas as rotas que aceitam `{account_id}` passam por `require_owned_account`:

`GET /whatsapp/accounts/{id}`, `/qr`, `/health`, `/messages`;
`POST /whatsapp/accounts/{id}/start`, `/stop`, `/logout`, `/messages`, `/media`.

Conta de outro tenant responde **404** (não 403): 403 confirmaria a existência
da conta de outra empresa.

`GET /whatsapp/accounts` filtra a resposta do Node pelos IDs que pertencem ao
tenant do token — o Node devolve todas as sessões porque não conhece tenants.

As rotas legadas (`/whatsapp/qr`, `/status`, `/start`, `/logout`, `/crm-sync`)
operam na conta primária (`WHATSAPP_PRIMARY_ACCOUNT_ID`, default `primary`) e
validam que ela pertence ao tenant do token.

---

## 4. Migração da instalação existente

Migração `b7d3e1f9a2c4_whatsapp_account_tenants`:

| Env | Default | Efeito |
|---|---|---|
| `WHATSAPP_LEGACY_ACCOUNTS` | `primary,secondary` | Contas a mapear |
| `WHATSAPP_LEGACY_TENANT_ID` | `default` | Tenant proprietário |
| `WHATSAPP_SERVICE_KEY` / `MARCOS_GAS_API_KEY` | — | Vira o hash da credencial inicial |

Isto é um **mapeamento registrado em banco**, não um fallback de código: não há
caminho que derive `tenant_id="default"` fora desta migração.

Se a chave não estiver no ambiente durante a migração, as linhas nascem com um
hash-sentinela (`!`) que **nunca autentica**; o gateway fica em `401` até o
operador rotacionar a credencial. Melhor falhar visivelmente do que operar no
tenant errado.

---

## 5. Operação

### Criar uma conta para uma empresa

```python
from app.infrastructure.database.connection import SessionLocal
from app.infrastructure.repositories.whatsapp_account_repository import (
    SQLAlchemyWhatsAppAccountRepository,
)

db = SessionLocal()
account, chave = SQLAlchemyWhatsAppAccountRepository(db).register(
    account_id="marcos-gas",
    tenant_id="default",
    label="Marcos Gás",
)
print(chave)  # aparece UMA vez; guarde no ambiente do gateway
```

### Rotacionar / revogar

```python
repo = SQLAlchemyWhatsAppAccountRepository(db)
conta, nova_chave = repo.rotate_key("marcos-gas")   # a anterior para de valer na hora
repo.revoke("conta-antiga")                          # recusa antes mesmo de checar a chave
```

### Configurar o gateway

```env
# Recomendado — uma chave por conta (obrigatório em multiempresa)
GASFLOW_ACCOUNT_KEYS={"marcos-gas":"<chave>","filial-sul":"<outra chave>"}

# Legado — vale SOMENTE para a conta primária
GASFLOW_PRIMARY_ACCOUNT_ID=primary
MARCOS_GAS_API_KEY=<chave da conta primary>
```

O boot loga `service-credentials.missing` com os **IDs** das contas sem
credencial (nunca as chaves). Sem credencial própria a conta não fala com o
backend, e o `crm-sync` falha explicitamente em vez de enviar lotes que serão
recusados um a um.

---

## 6. Testes

`backend/tests/test_whatsapp_tenant_isolation.py` — 19 casos, incluindo:

- contato da conta A visível em A e **invisível** em B;
- conversa de B não aparece para A;
- credencial de A com `account_id` de B → `403`;
- `tenant_id` forjado no corpo → ignorado;
- conta inexistente / chave errada / credencial ausente / credencial
  incompleta → `401`;
- revogação e rotação têm efeito imediato;
- usuário não lista, não abre QR, não para e não envia por conta alheia;
- identidade de serviço **não** é platform admin.

`whatsapp/tests/service-credentials.test.ts` — 11 casos de resolução de
credencial (mapa por conta, fail-closed, compatibilidade single-tenant).

---

## 7. Limitação conhecida (documentada, não escondida)

O **banco do gateway** (`whatsapp/data/app.db`) guarda contatos, listas e
campanhas em tabelas sem coluna de tenant. O isolamento por empresa está
implementado na fronteira de **conta** (que é o que autoriza operações) e no
**CRM** (onde os dados de negócio vivem). Duas empresas no mesmo gateway
compartilhariam as listas/campanhas do Node.

Caminho de correção, para quando houver multiempresa real no mesmo container:

1. o backend expõe `GET /internal/whatsapp/account` (autenticado pela própria
   credencial de conta) devolvendo `{account_id, tenant_id}`;
2. o gateway carrega o tenant no boot e passa a gravar `tenant_id` nas tabelas
   de `db.ts`;
3. todas as queries passam a filtrar por `tenant_id` (68 statements).

Enquanto isso, o desenho recomendado para multiempresa é **um gateway por
tenant** (o Compose já permite isso por projeto/stack), que dá isolamento
físico sem alterar o schema do Node.
