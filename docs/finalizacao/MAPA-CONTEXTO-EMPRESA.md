# MAPA DO CONTEXTO (multi-tenant atual → contexto empresarial canônico)

**Repo:** `matheusvinicius1406-cpu/GasFlow` · **Base:** main `fa395a2` + PR #104
(`fix/hardening-onda-1`) nos arquivos que ele já alterou (`auth_service.py`,
`tenant_mixin.py`, `relay/app/main.py` — patches desta frente partem da versão
do PR para não conflitar). **Premissa:** GasFlow é sistema de **uma empresa**,
não SaaS. Evidência por arquivo abaixo; contagens sobre o material baixado em
`gasflow-mission/backend/` (todos os `*_repository.py` + arquivos citados).
Chamadores em routers/services fora desse conjunto **não** foram contados um a
um (`search_code` indisponível/incompleto na onda 1) — onde isso importa, está
dito e o desenho falha alto justamente para denunciá-los.

## 1. Onde o tenant nasce

| Origem | Evidência |
|---|---|
| Bootstrap: tenant `default` ("GasFlow"), papéis e `admin-001` com membership ADMIN em `default` | `backend/app/application/security/auth_service.py` `_init_defaults` / `_persist_defaults_to_db` |
| Criação posterior de tenant + ADMIN automático ao criador | `auth_service.py:create_tenant`; endpoint protegido por `require_admin` + `is_platform_admin` (SEC-01C, `backend/tests/test_sec01c_tenants_platform_scope.py`) |
| Usuário novo com membership no tenant informado (default silencioso `default` na assinatura) | `auth_service.py:create_user(..., tenant_id="default")` |
| Conta WhatsApp / credencial de serviço têm `tenant_id` na própria linha; seed usa env `SERVICE_CREDENTIAL_TENANT` com fallback `default` | `whatsapp_account_repository.py`, `service_credential_repository.py`, `init_db.py:395` |
| Colunas com default de banco `default` | `auth_model.py` (`auth_sessions.tenant_id`), `whatsapp_retention_repository.py:30`, modelos de delivery (`tenant_id String default="default"`) |

`default` é, de fato, o contexto da empresa única: é onde o bootstrap coloca o
operador raiz e onde os dados reais vivem. O problema nunca foi o valor — foi
ele ser **herdado em silêncio** e **confundido com privilégio**.

## 2. Onde é resolvido (request → contexto)

- **Usuário:** `presentation/dependencies.py:get_tenant_context` →
  `AuthService.validate_token`: aceita access JWT do operador (traduzido para a
  sessão via `sid`) ou token opaco; a **linha da sessão** é a fonte de verdade
  do tenant. O cliente não escolhe tenant — bom desenho, preservado.
- **Login:** tenant vem da membership (`_get_membership`, primeira do usuário).
  **Sem membership, caía em `default` + OPERATOR** (`auth_service.py`, login).
  Contraste: `issue_session_for_driver` (QR) já fazia o certo — exige
  membership no tenant exato e papel DRIVER, senão `None`.
- **Refresh:** membership ausente também virava OPERATOR.
- **Validate:** sem membership no tenant da sessão, permissões zeravam
  (SEC-01B) mas o contexto seguia válido como OPERATOR em `default`.
- **Serviço WhatsApp:** tenant vem da **conta** resolvida pela credencial,
  nunca do corpo (`dependencies.py:require_whatsapp_service*`). Serviços
  internos (impressão/relay): tenant+escopo da linha em `service_credentials`
  (`require_service`). Ambos `role=SERVICE`, permissões vazias, fail-closed.
- **Relay:** `tenant_id`/`driver_id` são strings **declaradas pelo cliente**,
  sem vínculo com a credencial compartilhada (`relay/app/main.py`,
  `LocationBatch`); na prática `tenant=default`.

## 3. Onde é filtrado (query)

- Manual: `TenantMixin._filter_by_tenant()` / `_tenant_filter()`
  (`tenant_mixin.py`). Sem filtro global, event listener ou RLS evidenciados.
  Query que esquece o helper não filtra; repositório construído sem tenant
  filtrava por `default`.
- Exceções boas (tenant obrigatório): `crm_extras_repository.py` (4 classes),
  `qr_challenge_repository.py`, `whatsapp_retention_repository.py`.
- Sem tenant no construtor (escopo por método/linha, revisar à parte):
  `payment_repository.py` (3 classes), `route_repository.py`, repositórios de
  auth, conta WhatsApp e credencial de serviço.

## 4. Fallback silencioso para `default` (antes desta frente)

| Local | Ocorrências |
|---|---|
| Construtores `tenant_id: str = "default"` | **21** = `tenant_mixin.py` + 20 subclasses: client, delivery, delivery_persistence, inventory, order, order_item, product, route_plan, segmentation, vehicle, whatsapp_automation (1 cada) e financial_repositories (**8**) |
| Métodos com default | `delivery_persistence_repository.py` idempotência (`exists`/`get_result`/`record`); `auth_service.py` `create_user`, `get_user_context`, `get_users` |
| Fallback em runtime | login sem membership; refresh/validate/get_user_context sem membership → OPERATOR; `SERVICE_CREDENTIAL_TENANT` (`init_db.py:395`, **não** alterado: é configuração do servidor, explícita por env) |
| Default de coluna | `auth_sessions.tenant_id` e modelos de delivery (**não** alterados: sem migration destrutiva; a escrita passa a ser sempre explícita nas camadas acima) |
| `default` hardcoded explícito | `main.py` (snapshots/automação, passa `"default"` de propósito — legítimo, vira candidato a `COMPANY_TENANT_ID` numa passada mecânica) |
| Auditoria em `default` | falhas de login/troca de senha (agora `COMPANY_TENANT_ID` explícito) |

O PR #104 já tinha trocado a omissão no `TenantMixin` por warning e o login
sem membership por warning. Esta frente fecha o ciclo: **falhar alto**.

## 5. A cadeia perigosa (antes)

```
usuário sem membership
  → login emite sessão tenant=default, role=OPERATOR
  → validate zera permissões, mas mantém tenant=default
  → is_platform_admin(ctx) == True   (qualquer membro não-SERVICE de default)
  → composto com require_admin em rotas que só checam is_platform_admin,
    ou com um ADMIN sem membership, alcança escopo de plataforma
```

`is_platform_admin` (`dependencies.py`) retornava `True` para `SYSTEM` **ou
qualquer membro não-SERVICE de `default`** — até OPERATOR/VIEWER/DRIVER. O
impacto real dependia da composição do gate na rota (ex.: `/auth/tenants`
exige `require_admin` E `is_platform_admin`, então ali era "qualquer ADMIN de
`default` lista/cria tenants", risco documentado/testado como política
temporária SEC-01B).

## 6. Tokens de sessão em claro (antes)

- Opaco forte (256 bits, `domain/security/models.py:generate_token`), gravado
  **como está** em `auth_sessions.token` (unique); validação por igualdade.
  Dump do banco = sessões sequestráveis até expirar/revogar. TTL 60 min.
- Mesmo defeito em `driver_sessions.token`
  (`delivery_persistence_repository.py:SQLAlchemyDriverSessionRepository`),
  com agravante: `DriverSessionRecord.to_dict()` expõe o campo `token`.
- Contraste: refresh (operador e entregador) e QR challenge já guardam só
  hash — o padrão certo já existia no mesmo código.
- Acoplamento escondido: `_resolve_access_token` devolvia **o token em claro
  da linha** para traduzir JWT→sessão. Hashear sem mexer nisso quebraria o
  login JWT (buscaria o hash do hash). A resolução passou a ser por
  `session_id`.

## 7. Desenho aplicado nesta frente (resumo; detalhe no RELATORIO.md)

1. `COMPANY_TENANT_ID = "default"` nomeado em `domain/security/models.py`: o
   contexto da empresa, único e explícito. Tabelas/colunas/migrations intactas.
2. Fail-closed: login/refresh/validate/get_user_context sem membership ou
   papel válido recusam; construtores de repositório e métodos de idempotência
   sem tenant levantam `ValueError`; `create_user`/`get_users` idem.
3. Platform-admin por papel explícito validado na sessão (SYSTEM ou ADMIN da
   empresa), materializado em `TenantContext.is_platform_admin`; mera
   associação à empresa não é privilégio; SERVICE nunca.
4. Hash `sha256:<hex>` do token opaco em `auth_sessions` e `driver_sessions`,
   comparação constant-time, upgrade transparente da linha legada no primeiro
   uso (sessão viva não cai).
5. Relay: credencial assinada por entregador/dispositivo (HMAC, dual-accept
   com legado desligável) + token próprio do desktop opcional.

## 8. O que fica para o próximo passo (com plano, sem migration destrutiva)

1. **Chamadores que omitiam tenant** vão levantar `ValueError` nomeando o
   repositório — corrigir passando `ctx.tenant_id`/`COMPANY_TENANT_ID`. Medir
   pela CI + logs `tenant.context_missing` antes do deploy; é o risco
   principal desta frente (routers/services não contados).
2. **Superfície de tenants**: arquivar criação/listagem de tenants da API
   (empresa única) mantendo dados e coluna; ou manter só para SYSTEM.
   Decisão do dono; não removido aqui para não quebrar contrato/testes SEC-01C.
3. **Flag `is_platform` persistida** no usuário, se um dia houver admin da
   empresa que não deva ser plataforma — hoje ADMIN da empresa = plataforma,
   que é a semântica correta numa empresa só. Migration aditiva (coluna nova
   nullable + backfill dos ADMIN atuais), sem tocar nas existentes.
4. **Filtro automático** por contexto (event listener/RLS) em onda própria,
   com `test_cross_tenant_isolation.py` como rede — hoje o filtro continua
   manual via helper.
5. **Defaults de coluna** `default`: remover só com migration própria e
   auditoria de escritores; até lá são rede de segurança, não caminho normal.
6. **Relay**: atualizar mobile para usar `relay_driver_token`, configurar
   segredos, desligar legado (`RELAY_LEGACY_DRIVER_TOKEN=off`), rotacionar o
   token que esteve no APK e ligar `RELAY_DESKTOP_TOKEN`.
