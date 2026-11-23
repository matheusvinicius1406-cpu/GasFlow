# Achados, correções e riscos residuais

Cada item tem: sintoma observado, causa, o que foi feito e como verificar.
Evidências brutas em `evidence/`.

## Resumo

| ID | Severidade | Tema | Status |
|---|---|---|---|
| R-1 | Alta | Backend abortava no boot (dialeto SQL) | **Resolvido** |
| R-2 | Alta | Handshake TLS abortado para acesso por IP | **Resolvido** |
| R-6 | Alta | Itens de pedido gravados no tenant `default` | **Resolvido** |
| R-7 | Alta | Estoque sem `tenant_id` no insert/débito | **Resolvido** |
| R-8 | **Crítica** | Bypass de senha quando `password_hash` vazio | **Resolvido** |
| R-12 | **Alta** | IP do cliente forjável por `X-Forwarded-For` | **Resolvido** |
| R-13 | **Alta** | Segredos de token efêmeros (`/tmp`) a cada recriação | **Resolvido** |
| R-3 | Média | `/auth/mobile/login` inutilizável para entregador novo | Aberto (decisão) |
| R-5 | Média | Políticas de rate limit não casam com `/api/*` | **Resolvido** |
| R-14 | Média | Token em query string nos logs de Caddy/nginx/backend | **Resolvido** |
| R-15 | Média | Falha do Redis desprotegia `/auth/login` (fail-open) | **Resolvido** |
| R-16 | Média | Lockout de operador permite DoS e enumeração de conta | Aberto (P2) |
| R-4 | Baixa | Três superfícies de entregador + tenant fixo no legado | Aberto |
| R-9 | Baixa | 500 pontual após restart do Postgres | Aceito |
| R-10 | Média | Backup sem destino independente (um disco só) | Limitação |
| R-11 | Baixa | Produtos duplicados no tenant de laboratório | Higiene de lab |

---

## R-1 — Backend abortava no boot · **Resolvido**

**Sintoma:** log de boot com erro de dialeto SQL ("schema migration leve
falhou"), backend sem subir.

**Causa:** SQL incompatível com o dialeto no caminho de preparação.

**Verificação:** `evidence/01_BOOT.txt` — `alembic current` = `a4b5c6d7e8f9
(head)`, 69 tabelas, **0** ocorrências do erro no log.

---

## R-2 — TLS abortado para clientes que acessam por IP · **Resolvido**

**Sintoma:** `openssl s_client -connect 192.168.0.204:443` (sem
`-servername`) devolvia `TLSV1_ALERT_INTERNAL_ERROR`; navegador no celular
não abria `https://192.168.0.204`.

> **Nota histórica:** o sintoma foi observado quando o servidor estava em
> `192.168.0.204`. O IP atual é `192.168.0.211` (DHCP); a correção e a
> verificação valem para qualquer IP configurado em `GASFLOW_LAN_IP`.

**Causa:** navegador/Android **não enviam SNI em conexão por IP** (RFC 6066).
Com dois sites no Caddy, sem SNI ele não escolhe certificado e aborta.

**Correção:** `default_sni {$GASFLOW_LAN_IP}` no bloco global do `Caddyfile`.

**Verificação:** handshake sem SNI passa; `verify_lan_https.py` valida a
cadeia → 9/9 (`evidence/06_HTTPS.txt`).

---

## R-6 — Itens de pedido no tenant errado · **Resolvido**

**Sintoma:** pedidos no tenant `gasflow_home_server_lab` com `order_items`
gravados em `tenant_id='default'` (0 itens visíveis no tenant).

**Causa:** `SQLAlchemyOrderItemRepository._to_model` não passava
`tenant_id`; a coluna caía no default `"default"`. Como a leitura é filtrada
por tenant, o item sumia — e, porque o código do pedido reinicia por tenant
(`000001`, `000002`…), itens de tenants distintos colidiam no mesmo bucket.

**Correção:** `tenant_id=self.tenant_id` na criação do modelo; 4 linhas
existentes no laboratório corrigidas (`UPDATE 4`).

**Verificação:** `select tenant_id, order_codigo ... from order_items` mostra
todos no tenant correto; teste novo
`tests/test_order_item_tenant_isolation.py` (2 passed).

> Mesma classe do R-7. Vale auditar qualquer repositório que herde
> `TenantMixin` e construa modelo sem `tenant_id` explicitamente.

---

## R-7 — Estoque sem `tenant_id` · **Resolvido**

**Sintoma:** `inventory` criado/atualizado sem tenant, invisível para o
tenant real.

**Correção (na árvore de trabalho):**
`inventory_repository.py` passa `tenant_id=self.tenant_id` no insert e nos
`UPDATE` atômicos de débito.

**Verificação:** `select tenant_id, count(*) from inventory group by 1`
mostra somente `gasflow_home_server_lab`.

---

## R-8 — Bypass de autenticação no login de entregador · **Resolvido**

**Sintoma (código):** em `/auth/mobile/login` e no login legado
`/api/v1/driver/auth/login`:

```python
if driver.password_hash:
    if not bcrypt.checkpw(...):
        raise 401
```

Quando `password_hash` era vazio/NULL a checagem era **pulada** — qualquer
senha autenticava. O fluxo canônico de criação de entregador
(`POST /api/v1/admin/drivers`) **nasce** com esse campo vazio, então a
condição era alcançável.

**Correção:** falha fechada nos dois caminhos — sem hash, `401`.

**Verificação:** `tests/test_driver_login_requires_password_hash.py` (2
passed) cobre mobile e legado com senha arbitrária. A suíte
`test_driver_mobile.py` continua passando (sem regressão).

**Runtime:** a imagem `sha256:0c7373b5…` (03/11 15:53Z) ainda tinha o código
antigo. Em 04/11 12:49Z o backend foi reconstruído e o container recriado às
12:51Z; a imagem atual (`sha256:ce593188…`) contém `stored_hash` nos dois
caminhos (`evidence/IMAGE_IDENTITY.txt`).

**Impacto no laboratório:** nenhum entregador ficou bloqueado — o único
existente tem username vazio e autentica pelo fluxo principal.

---

## R-3 — `/auth/mobile/login` inutilizável para entregador criado hoje · **Aberto**

**Sintoma:** `401` mesmo com a senha correta.

**Causa:** três fatos combinados:

1. `/auth/mobile/login` busca em `delivery_drivers.username` +
   `password_hash`;
2. `POST /api/v1/admin/drivers` grava a credencial em `auth_users` e **não**
   preenche as colunas de `delivery_drivers`;
3. O login legado ainda usa `tenant_id="default"` fixo no repositório.

**O que foi feito:** documentado o fluxo suportado (`POST /auth/login` +
`/driver/*`), que funciona ponta a ponta (login `200`, `/driver/me` `200`).
O laboratório foi provisionado por esse caminho.

**Decisão pendente:** (a) descontinuar `/auth/mobile/login`, ou
(b) fazer o create-driver popular `delivery_drivers.username/password_hash`.
Recomendo (a): manter duas credenciais para o mesmo entregador duplica
superfície de ataque.

---

## R-5 — Políticas de rate limit não casam com `/api/*` · **Resolvido**

**Sintoma (código):** `_get_policy()` comparava prefixos como `/auth/login`,
`/orders`, `/driver` com o path **completo**. O SPA chama `/api/...`, então
nenhuma política específica casava e tudo caía em `read` (**120/min**), num
único bucket `client_id + ":api"`.

**Efeito:** o limite existia (não era bypass), mas `login`, `mutation` e
`admin` ficavam inertes para o SPA, e toda a API compartilhava um bucket por
IP — o que podia gerar `429` em uso intenso legítimo.

**Correção:** `/api` e `/api/v1` são removidos antes do match; a chave passou
a ser `gasflow:{env}:{política}:{grupo}:{identidade}`. O grupo é o prefixo
que casou (`auth/login`, `auth/me` quando cai em `read`, `orders`…), então
requisições de leitura não consomem a cota de login. Detalhes e números em
`SECURITY_HARDENING.md` §2.

**Verificação:** `backend/tests/test_rate_limit_hardening.py` (novas classes
`TestPoliticaEGrupo` e `TestChaveDeBucket`).

---

## R-12 — IP do cliente forjável · **Resolvido (alta)**

**Sintoma:** o Caddy gravava `X-Forwarded-For` e o backend tinha um caminho
(`RATE_LIMIT_TRUST_PROXY=1`) que confiava no header. O nginx ainda somava
`$proxy_add_x_forwarded_for`. Qualquer cliente escolhia o próprio IP — e,
portanto, o próprio bucket de rate limit e o IP da trilha de auditoria.

**Correção:** header único (`X-GasFlow-Client-IP`) sobrescrito pelo Caddy;
`X-Forwarded-For` deixou de existir na cadeia e não é lido por nenhum código.
O backend só aceita o header quando o peer pertence a
`CLIENT_IP_TRUSTED_PROXIES`. `X-Forwarded-Proto` passou a usar `map` no nginx
(antes o TLS chegava ao backend como `http`).

**Verificação:** `backend/tests/test_client_ip_chain.py` (12 cenários,
incluindo forja de `CF-Connecting-IP` e de `X-Forwarded-For`).

---

## R-13 — Segredos de token efêmeros · **Resolvido (alta)**

**Sintoma:** sem `*_FILE`, `ensure_file_secret` gravava em `/tmp` do
container. Cada recriação gerava segredo novo: sessões de entregador, console
e links públicos de rastreamento morriam sem erro aparente.

**Correção:** volume nomeado `gasflow_secrets` + os três `*_FILE`. Arquivo
gerado uma única vez, escrito de forma atômica e `chmod 600`. Em produção,
arquivo existente porém inválido **derruba o boot** (`strict_if_invalid`) em
vez de regenerar em silêncio.

**Verificação:** hash dos três arquivos idêntico antes/depois de
`--force-recreate backend` (`SECURITY_HARDENING.md` §4).

---

## R-14 — Tokens em log · **Resolvido (média)**

**Sintoma:** `log { format console }` do Caddy e o `log_format combined` do
nginx registram o URI completo, incluindo `?token=…` (link de rastreamento e
handshake `/ws`). O backend logava o path cru, que pode conter token.

**Correção:** Caddy apaga a query e os headers `Authorization`/`Cookie`;
nginx usa `$uri` (sem query); backend sanea o path e aplica
`RedactingFilter` em todos os loggers (inclui `uvicorn.error`).

**Verificação:** canário em query HTTP, handshake WS e path sensível, seguido
de `docker logs | Select-String <canário>` nos três containers
(`SECURITY_HARDENING.md` §3) + `tests/test_log_redaction.py`.

---

## R-15 — Falha do Redis desprotegia o login · **Resolvido (média)**

**Sintoma:** qualquer exceção no limiter era engolida com `allow`, inclusive
em `/auth/login`. Redis fora do ar = brute force sem limite.

**Correção:** exceção cai para o limiter em memória; se ele também falhar,
políticas sensíveis respondem **503** (fail-closed). As demais continuam
fail-open para não transformar indisponibilidade de cache em queda total.

**Verificação:** `TestFalhaDoLimiter` em `tests/test_rate_limit_hardening.py`.

---

## R-16 — Lockout de operador: DoS e enumeração · **Aberto (P2)**

**Sintoma:** 5 falhas travam a conta por 15 min; a resposta
"Account is temporarily locked" só aparece para usuário existente — confirma
enumeração. Um terceiro que saiba o username mantém a conta travada.

**Feito agora:** a mensagem passou a ser a mesma de credencial inválida
(não revela existência) e o balde pré-auth passou a incluir o IP, evitando
que um atacante consuma a cota global do username.

**Pendente (P2):** o lockout em si continua DoS-ável. Alternativas:
backoff progressivo (1/5/15 min) por *(usuário, IP)* em vez de lockout de
conta, ou CAPTCHA após N falhas. Exige decisão de produto; não foi alterado
para não mudar semântica de autenticação neste ciclo.

---

## R-4 — Três superfícies de entregador · **Aberto (baixo)**

Existem, simultaneamente:

| Superfície | Auth | Situação |
|---|---|---|
| `/driver/*` | sessão principal + papel DRIVER | **usar** |
| `/api/v1/driver/*` | `driver_sessions` | 401 com token de sessão principal |
| `/api/driver/v1/*` e `/auth/mobile/login` | sessão própria/JWT mobile | legado, marcado no código |

Risco: cliente novo escolher a errada e receber 401 sem explicação. Já está
registrado no código como legado; falta um aviso explícito no contrato
público (feito em `AUTH_CONTRACT.md`).

---

## R-9 — 500 pontual após restart do Postgres · **Aceito**

**Sintoma:** a primeira requisição que toca o banco após reiniciar o
Postgres devolve `500`; as seguintes voltam a `200`.

**Causa:** conexão morta no pool durante a janela de recuperação.
`pool_pre_ping=True` está ativo e a recuperação é automática em segundos.

**Aceito** com nota operacional em `OPERATIONS.md` §3. Se incomodar, um
retry no cliente resolve sem mudar o servidor.

---

## R-10 — Backup sem destino independente · **Limitação**

O host tem um disco só. O manifest registra `"off_host": false`. Backup
protege contra erro de operação, **não** contra perda do disco. Pendência P1:
segundo volume/HD externo e só então `--confirm-off-host`.

---

## R-11 — Produtos duplicados no laboratório · **Higiene**

`POST /api/v1/products` **ignora** `codigo` e gera o seu próprio. O seeder
tentou ser idempotente por código e criou `000001`…`000006` (três pares).
Além disso, entrada de estoque é **aditiva**: rodar o seeder duas vezes
dobrou a quantidade (50 → 100).

Não afeta produção, mas o tenant de laboratório tem 6 produtos para 2 SKUs.
Limpar com `DELETE`/inativação antes de usar como demonstração.
