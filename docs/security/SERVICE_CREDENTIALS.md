# Credenciais de serviço — geração, ciclo de vida e modo central

Documento de referência das identidades de máquina usadas por **impressão**
(`printer.agent`) e **relay de localização** (`driver.relay`). Substitui a
prática antiga de reutilizar a chave do gateway WhatsApp (`waApiKey` /
`WHATSAPP_SERVICE_KEY`) nesses dois consumidores.

> Nenhum valor real de segredo aparece neste documento. Chaves são emitidas
> uma única vez e nunca devem ser commitadas, coladas em issue ou em log.

## 1. Contratos por modo

| | Desktop `local` | Desktop `central` | Home Server |
|---|---|---|---|
| Backend | embutido (uvicorn + SQLite) | remoto | processo próprio |
| Credencial de impressão | `printServiceKey` gerada **nesta** instalação | credencial de **dispositivo** emitida pelo admin | não usa |
| Credencial do relay | `relayServiceKey` gerada nesta instalação | a mesma credencial de dispositivo | não usa |
| Registro no servidor | seed do backend embutido (`PRINTER_SERVICE_KEY` / `RELAY_SERVICE_KEY`) | `POST /admin/service-credentials/devices` | — |
| Chave global compartilhada | não existe | **proibida** | **proibida** |

Por que o Home Server não recebe essas chaves: a impressora USB e a escuta do
relay estão na máquina do operador, não no servidor. Uma chave global no
Compose daria a qualquer Desktop acesso de impressão/relay a **todas** as
empresas do deploy e não seria revogável por dispositivo. Por isso
`PRINTER_SERVICE_KEY`, `RELAY_SERVICE_KEY` e `SERVICE_CREDENTIAL_TENANT` **não**
estão nos arquivos Compose — só o backend embutido do modo local as injeta.
No Home Server o caminho é a credencial individual de dispositivo (seção 5.2).

## 2. Geração

Duas implementações, o mesmo formato de 256 bits:

- **Desktop** (`desktop/src/main/service-key.ts`): `node:crypto.randomBytes(32)`
  → base64url sem padding (43 caracteres). CSPRNG do sistema operacional
  (`BCryptGenRandom` no Windows, `getrandom(2)`/`/dev/urandom` no Linux).
  Nunca `Math.random`, `Date.now`, UUID não criptográfico ou hash de dado
  previsível. Executa apenas no main process — o renderer é sandboxed e não
  tem acesso a `node:crypto`.
- **Backend** (`generate_service_key()`): `secrets.token_bytes(32)` com o
  mesmo encoding. Usado na emissão de credencial de dispositivo e na rotação.

Formato aceito pelo backend na instalação de uma chave provisionada:
`^[A-Za-z0-9_-]{43}$`. Chave fora desse formato é recusada com 422 (backend) ou
`ok:false` (IPC do Desktop).

Chaves legadas (`print-…`, `relay-…`, geradas por `Math.random` em versões
anteriores) **continuam válidas** até uma rotação explícita: regerar o valor
localmente produziria 401, porque o servidor guarda apenas o hash registrado.

## 3. Armazenamento

- **Desktop**: `secrets.bin` ao lado de `settings.json`, cifrado por
  `safeStorage` (DPAPI no Windows). Os campos ficam **fora** do
  `settings.json`. Sem cofre disponível, o app não grava segredo em texto puro
  e avisa o operador.
- **Backend**: tabela `service_credentials`, coluna `key_hash` (SHA-256 hex,
  único). A chave em claro nunca é persistida. `key_prefix` guarda os 12
  primeiros caracteres **apenas para auditoria** — é o máximo que uma listagem
  devolve.
- Comparação em tempo constante (`hmac.compare_digest`), fail-closed para
  chave ausente, desconhecida, revogada ou fora da janela de transição.

## 4. Escopos e tenant

| Escopo | Rotas |
|---|---|
| `printer.agent` | `GET /printer/agent/next`, `POST /printer/agent/jobs/{id}/result`, `POST /printer/agent/status` |
| `driver.relay` | `POST /api/v1/internal/driver/location/relay` |

- Escopo desconhecido é recusado no cadastro (`ensure_known_scopes`): não há
  `*` nem herança de permissões de usuário.
- O **tenant vem da credencial**, nunca do corpo. No relay, `tenant_id` no
  payload é opcional e só confirma o vínculo; divergência responde **403**.
- Credencial válida sem o escopo responde **403**; chave inexistente/revogada
  responde **401**.
- `tenant_id` de dispositivo é o tenant da sessão do administrador que o
  registrou. O mesmo `device_id` em outra empresa recebe **409** (não é
  adotado).

## 5. Provisionamento

### 5.1 Modo local (automático)

No primeiro boot o Desktop gera `printServiceKey` e `relayServiceKey` e as
injeta no backend embutido como `PRINTER_SERVICE_KEY` / `RELAY_SERVICE_KEY`
(mais `SERVICE_CREDENTIAL_TENANT`, default `default` na instalação
single-tenant). O seed do backend:

- cria a credencial apenas se a env existir (fail-closed);
- **nunca** sobrescreve uma credencial já registrada;
- registra aviso `service_credentials.seed.key_mismatch` quando a env não
  corresponde ao hash registrado (indício de cofre perdido).

### 5.2 Modo central (credencial por dispositivo)

1. O administrador autenticado registra o dispositivo no tenant correto:

   ```bash
   curl -fsS -X POST "$CENTRAL_URL/admin/service-credentials/devices" \
     -H "Authorization: Bearer $ADMIN_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{"device_id":"loja-centro-01","scopes":["printer.agent","driver.relay"]}'
   ```

2. A resposta traz `service_key` **uma única vez**. Instale no computador em
   **Configurações → Impressora → Credencial deste computador**, selecionando
   “Dispositivo (central)”. A chave vai para o cofre DPAPI do app.
3. O Desktop usa essa identidade para impressão e ingestão do relay. Sem
   credencial, os dois serviços **não iniciam** (fail-closed) e o log explica
   que é preciso registrar o dispositivo.

O `device_id` é um apelido estável (hostname/patrimônio): 2–40 caracteres
`[a-z0-9._-]`, único globalmente, prefixado por `device:` no banco.

## 6. Rotação

Rotação é sempre uma operação administrativa explícita — reiniciar o app não
rotaciona nada.

```bash
# serviço local ou dispositivo (device_id)
curl -fsS -X POST "$CENTRAL_URL/admin/service-credentials/devices/loja-centro-01/rotate" \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"grace_minutes":10}'

# serviço semeado por env (modo local)
curl -fsS -X POST "$CENTRAL_URL/admin/service-credentials/print/rotate" \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"grace_minutes":0}'
```

Fluxo:

1. administrador autenticado (`settings.update`, na prática `admin.*`);
2. tenant e serviço identificados pelo registro — não pelo corpo;
3. chave nova de 256 bits gerada no servidor;
4. novo hash gravado; resposta devolve a chave em claro **uma vez**;
5. componente autorizado recebe a chave (tela do Desktop);
6. comunicação validada (fila de impressão / ingestão do relay);
7. a chave anterior deixa de valer ao fim da janela (ou na hora, com
   `grace_minutes: 0`);
8. evento `SERVICE_CREDENTIAL_ROTATED` em `auth_audit_log`, com prefixo e
   metadados — nunca a chave ou o hash.

Janela de transição: `grace_minutes` (0–120). O hash anterior fica em
`previous_key_hash` e expira em `previous_key_expires_at`; vencido, a
autenticação falha mesmo sem limpeza manual. Não há dois segredos ativos
permanentemente. Revogar encerra a janela imediatamente.

## 7. Revogação

```bash
curl -fsS -X POST "$CENTRAL_URL/admin/service-credentials/devices/loja-centro-01/revoke" \
  -H "Authorization: Bearer $ADMIN_TOKEN"
```

Efeito imediato: a credencial (e a chave em transição) responde 401 na
próxima chamada. Use ao desativar um computador, trocar de operador ou
suspeitar de vazamento. O evento `SERVICE_CREDENTIAL_REVOKED` é auditado. O
seed **não** reativa credencial revogada.

## 8. Recuperação após perda do `secrets.bin`

Sintoma: o banco preserva a credencial antiga, o Desktop perde o cofre e passa
a receber 401. O app avisa “credencial de impressão recusada” e registra o
motivo no estado local — não fica em 401 silencioso. O backend registra
`service_credentials.seed.key_mismatch` no modo local.

Procedimento (nunca “apagar a tabela”, nunca aceitar automaticamente a chave
nova que o Desktop gerou):

1. O administrador confere **fisicamente** que o computador é o dispositivo
   esperado (`device_id`/patrimônio).
2. Rotaciona a credencial daquele dispositivo (seção 6). Se o nome do
   dispositivo não for conhecido, a listagem
   `GET /admin/service-credentials` mostra `kind`, prefixo e status — nunca a
   chave.
3. Instala a chave nova no app (Configurações → Credencial deste computador).
4. Valida impressão/relay e, se havia suspeita de vazamento, revoga qualquer
   credencial antiga remanescente.

No **modo local**, o mesmo fluxo se aplica: rotacione `print` e `relay`
separadamente e instale cada chave na tela (seletor “Impressão (local)” /
“Relay (local)”). Se a senha do admin também foi perdida com o cofre, o
reset de senha do backend local vem primeiro; nada disso reativa a chave
antiga.

## 9. Banco e auditoria — revisão

- `name` único global; `key_hash` único; índice `(tenant_id, status)`.
- `status` ∈ `ACTIVE`/`REVOKED`; `revoked_at`; `created_at`/`updated_at`.
- `previous_key_hash` + `previous_key_expires_at` para a janela de transição.
- Nenhum endpoint devolve `key_hash`; a chave em claro só aparece na resposta
  de criação/rotação.
- Auditoria: `SERVICE_CREDENTIAL_CREATED`, `SERVICE_CREDENTIAL_ROTATED`,
  `SERVICE_CREDENTIAL_REVOKED` em `auth_audit_log`, com `before_json`/
  `after_json` sem segredo.

## 10. Riscos residuais

- `key_prefix` (12 caracteres) é exibido em listagens/auditoria por design;
  não é segredo suficiente para autenticar, mas reduz a entropia efetiva
  desconhecida de quem vê a listagem em 72 bits — aceitável para auditoria e
  consistente com `whatsapp_accounts`.
- A credencial de serviço não expira sozinha; a revogação é operacional. Um
  dispositivo desativado sem revogação continua válido até a próxima ação
  administrativa.
- O Desktop não tem UI de rotação: a emissão é feita pelo administrador via
  API e a instalação pela tela de credencial. A rotação não é automática por
  design.
