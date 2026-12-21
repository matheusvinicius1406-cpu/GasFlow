# Runbook operacional — Home Server, backup e recuperação

Complementa `docs/home-server/OPERATIONS.md` (Gate 1) e
`docs/home-server/SECURITY_HARDENING.md`. Este documento cobre os cenários de
continuidade exigidos na finalização (§14) e registra, sem maquiar, o que não
pôde ser exercitado nesta execução.

> **Estado da evidência (reverificado em 09/11/2026):** o Docker daemon desta
> máquina está parado (`docker info` → não conecta em
> `npipe:////./pipe/dockerDesktopLinuxEngine`) e não existe runtime isolado
> (sem Podman/containerd/colima, o WSL não tem `dockerd`). Iniciar o Docker
> Desktop reativaria containers de projetos não autorizados (`gasflow`/e2e e
> `twenty`, ambos com `restart: unless-stopped`/`always`), o que a autorização
> proíbe explicitamente. Portanto **nenhum procedimento de runtime abaixo foi
> executado nesta sessão** — estão documentados e validados apenas na parte
> estática, sempre com o project name obrigatório `gasflow-hs-finalization`:
>
> | Pilha (`-f prod -f homeserver -f <overlay> --env-file deploy/home-server/.env.lab`) | `config --quiet` |
> |---|---|
> | `docker-compose.homeserver.lab.yml` | **exit=0** |
> | `docker-compose.homeserver.lan.yml` | **exit=0** |
> | `docker-compose.homeserver.tunnel.yml` | **exit=0** (sem `TUNNEL_TOKEN` a pilha **falha fechada**) |
>
> Execução real de stack, healthcheck, backup e restore continua **PENDENTE**.
> Evidência completa da reauditoria (totais de testes, classificação das 21
> falhas, migrações, segurança): `docs/release/FINAL_MISSION_100/HOMOLOGATION_2026-11-09.md`.

---

## 1. Subir o laboratório

```bash
cd GasFlow-integration

# stack completa (lab + borda TLS da LAN)
docker compose -p gasflow-hs-lab \
  -f docker-compose.prod.yml \
  -f docker-compose.homeserver.yml \
  -f docker-compose.homeserver.lab.yml \
  -f docker-compose.homeserver.lan.yml \
  --env-file deploy/home-server/.env.lab up -d
```

Verificações que **de fato** provam saúde (não basta o processo existir):

```bash
docker compose -p gasflow-hs-lab ps            # todos "healthy"
curl -fsS http://127.0.0.1:8088/health         # backend responde
curl -fsS http://127.0.0.1:8088/ready          # dependências prontas
curl -fsS https://gasflow.home/ -k             # borda TLS da LAN
```

`/ready` é a checagem que importa: `/health` responde mesmo com banco fora.

---

## 2. Backup

Ordem obrigatória — confirmar o alvo **antes** de copiar:

```bash
# 1. Confirmar que é o banco de laboratório
docker exec gasflow-hs-lab-postgres \
  psql -U gasflow_lab -d gasflow_lab -tAc "select current_database()"
# -> gasflow_lab   (se vier outra coisa, PARE)

# 2. Dump (senha por socket/`.pgpass`, nunca em argv)
docker exec gasflow-hs-lab-postgres \
  pg_dump -U gasflow_lab -d gasflow_lab --format custom --file /tmp/backup.dump

# 3. Trazer para o host e registrar tamanho + hash
docker cp gasflow-hs-lab-postgres:/tmp/backup.dump ./backup-$(date +%F).dump
sha256sum ./backup-$(date +%F).dump
ls -l  ./backup-$(date +%F).dump
```

O dump só é considerado válido quando existe, tem tamanho plausível e a magia
`PGDMP` (5 bytes iniciais):

```bash
head -c 5 ./backup-2026-11-06.dump   # -> PGDMP
```

---

## 3. Restauração (sempre em banco isolado primeiro)

```bash
# 1. Banco descartável
docker exec gasflow-hs-lab-postgres \
  psql -U gasflow_lab -d postgres -c "CREATE DATABASE gasflow_lab_restore;"

# 2. Restaurar no descartável
docker cp ./backup-2026-11-06.dump gasflow-hs-lab-postgres:/tmp/restore.dump
docker exec gasflow-hs-lab-postgres \
  pg_restore -U gasflow_lab -d gasflow_lab_restore --exit-on-error /tmp/restore.dump

# 3. Comparar schema e migração
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d gasflow_lab_restore \
  -tAc "select version_num from alembic_version"
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d gasflow_lab_restore \
  -tAc "select count(*) from information_schema.tables where table_schema='public'"
```

Só depois de o restore isolado bater com a origem é que se considera promover.
`gasflow_lab_restore` é descartável e deve ser dropado ao final.

---

## 4. Migrações

O backend roda `alembic upgrade head` no boot (compose) — a migração **antecede**
o uvicorn.

```bash
docker exec gasflow-hs-lab-backend alembic current
docker exec gasflow-hs-lab-backend alembic heads
```

As três migrações desta finalização são **aditivas**:

| Revisão | O que faz |
|---|---|
| `b7d3e1f9a2c4` | cria `whatsapp_accounts` e mapeia a conta legada |
| `c9e1f3b5d7a8` | cria endereços/tags/VIP/preço por segmento e faz backfill do endereço principal |
| `e5a7c9d1f3b6` | troca a unicidade de `idempotency_keys` para `(tenant_id, key)` |

Nenhuma remove coluna, tabela ou dado.

**Compatibilidade de dialeto (correção de 06/11/2026):** `c9e1f3b5d7a8`
usava `server_default=sa.text("0"/"1")` em colunas booleanas, o que compila
para `BOOLEAN DEFAULT 0/1` e o PostgreSQL recusa
(`default expression is of type integer`). Agora usa
`sa.false()`/`sa.true()` (compila para `false`/`true` no PostgreSQL e `0`/`1`
no SQLite) e o backfill grava `TRUE`. A regressão é coberta por
`test_boolean_server_defaults_are_dialect_safe`.

**Limite da prova:** a cadeia foi executada de `a4b5c6d7e8f9` até `head`
apenas em **SQLite isolado** (75 tabelas, backfill conferido). A execução em
**PostgreSQL não foi feita** nesta máquina: não há servidor, `psql`/`pg_dump`
nem daemon Docker. O SQL offline para PostgreSQL foi gerado e inspecionado
(`DEFAULT false/true`, sem `BOOLEAN DEFAULT 0/1`), mas isso é análise estática,
não execução.

---

## 5. Cenários de falha

### 5.1 Falta de energia / reboot do servidor

O que volta sozinho: `postgres`, `redis`, `backend`, `frontend`, `whatsapp`,
`caddy` (`restart: unless-stopped` no overlay LAN). O laboratório puro usa
`restart: "no"` de propósito.

Depois do reboot, verificar nesta ordem: `ps` (healthy) → `/ready` → login →
WebSocket do painel. Sessão de WhatsApp não reconecta sozinha se o volume
`_whatsapp_auth` não estiver intacto.

### 5.2 Perda de internet

- A LAN continua funcionando (Caddy + Caddyfile com `local_certs`).
- O túnel cai; o cloudflared reconecta sozinho ao voltar a rede.
- Entregador fora da WiFi do depósito perde o relay: o Mobile mantém a fila
  offline e sincroniza na reconexão.

### 5.3 Perda de sessão do WhatsApp

Sintomas: `/api/ready` com conta `disconnected`, logs `session.logged_out`.

```bash
docker compose -p gasflow-hs-lab ... exec whatsapp ls /app/baileys_auth
# vazio -> é preciso parear de novo (QR protegido, ação humana)
```

Pareamento exige o QR na rota autenticada (`/api/whatsapp/accounts/:id/start` +
`/qr`). **Nunca** fotografar ou copiar o QR para documentação.

### 5.4 Banco indisponível

`/health` continua 200 (processo vivo), `/ready` falha. Não reiniciar o backend
em loop: verificar `docker logs gasflow-hs-lab-postgres` e espaço em disco.
O backend não deve ser marcado como saudável com o banco fora — é por isso que
a readiness existe separada do health.

### 5.5 Falha de atualização do Mobile

O app valida tamanho, SHA-256, applicationId, versionCode, versionName e o
SHA-256 do **certificado** antes de entregar o APK ao `PackageInstaller`. Falha
= nenhuma instalação, app continua na versão atual. Downgrade é bloqueado.

Se o manifesto publicado ficar inconsistente, o app rejeita e mantém a versão
instalada: o efeito é "não atualizou", nunca "instalou algo errado".

> **Atenção ao APK universal (06/11/2026):** o `app-release.apk` presente em
> `mobile/android/app/build/outputs/apk/release/` contém as ABIs
> `arm64-v8a`, `armeabi-v7a`, `armeabi`, `x86` e `x86_64`, mas
> `librnscreens.so` existe **somente** em `arm64-v8a`. Como
> `ScreensModule` chama `System.loadLibrary("rnscreens")`, instalar esse APK
> em aparelho não-arm64 tende a falhar em runtime. **Não distribuir este
> artefato universal.** O build de release comprovado é
> `-PreactNativeArchitectures=arm64-v8a` (ajuste o default do
> `gradle.properties` ou corrija o build das demais ABIs antes de publicar).
> Este APK não foi validado em aparelho físico.

### 5.6 Falha de atualização do Desktop / rollback

`allowDowngrade: false` — não existe rollback automático. Recuperação manual:

1. baixar a release anterior nas Releases do GitHub;
2. fechar o app;
3. instalar por cima (o NSIS mantém `userData`, `deleteAppDataOnUninstall:
   false`).

O instalador não é assinado (sem certificado Authenticode): o SmartScreen
mostra aviso e não há como provar a origem do binário. **Pendência conhecida.**

---

## 6. Portas publicadas (revisão §15)

| Serviço | Publica | Justificativa |
|---|---|---|
| `frontend` | `127.0.0.1:8088` | inspeção/smoke local; loopback apenas |
| `caddy` | `${GASFLOW_LAN_IP}:443` + `127.0.0.1:443` | única borda da LAN |
| `cloudflared` | **nenhuma** | só conexões de saída |
| `postgres` | **nenhuma** | rede interna |
| `redis` | **nenhuma** | rede interna |
| `backend` | **nenhuma** | rede interna (o Caddy alcança) |
| `whatsapp` | **nenhuma** | rede interna |

Nenhum serviço escuta em `0.0.0.0`.

---

## 7. O que continua pendente de prova

| Item | Bloqueio |
|---|---|
| Subida do stack e healthchecks reais | Docker daemon parado e sem runtime isolado; iniciar o Desktop reativaria projetos não autorizados |
| Backup + restore executados | depende do stack |
| Migração executada em PostgreSQL | sem servidor/`psql`/`pg_dump`/Docker; só SQLite isolado foi exercitado |
| Pareamento/envio real do WhatsApp | número de teste dedicado (ação humana) |
| Túnel com Cloudflare Access | credenciais/domínio + Access configurado; `TUNNEL_TOKEN` ausente (fail-closed) |
| Teste físico do APK 1.2.2 | aparelho Android por USB; além disso o APK atual é universal com `librnscreens.so` só em arm64 |
| Assinatura Authenticode do Desktop | certificado de code signing |

**Evidência desta revisão (06/11/2026):** backend completo, frontend, mobile,
desktop e WhatsApp têm logs de execução em
`%TEMP%\opencode\gasflow-gate-20261106-130634`; a cadeia de migrações foi
repetida em SQLite isolado (`14-migrations-sqlite-lab-rerun.log`). O que não
tem log de runtime nesta máquina não é apresentado como executado.

**Evidência da reauditoria (09/11/2026)** — logs em
`%TEMP%\opencode\gasflow-gate-final-20261109\`:

- suíte oficial do backend (`-m "not live and not slow"`): **2645 passed,
  21 failed, 15 skipped, 17 deselected** em 47m40s; as 21 falhas estão
  classificadas por bisseção em `HOMOLOGATION_2026-11-09.md` (12 são regressão
  de contrato de serviço, 1 invariante de roles, 1 teste desatualizado, 1 órfão,
  1 sobre-ristrito, 5 ambiente/AppLocker, 1 benchmark de tempo);
- 7 grupos isolados reexecutados com comando explícito: **419 testes, todos
  `exit=0`** (`10..16-*-rerun.log` + `.cmd.txt`);
- frontend **90 arquivos / 528 testes, `exit=0`**; WhatsApp 187; Desktop 189;
  Mobile 166 + `tsc --noEmit` ok; `ruff check` ok;
- varredura de segredos no diff `a16fa6d..8080ba2` (20.231 linhas): **0
  casamentos**;
- Docker continua parado; `.env.lab` confirmado fora do git (`.gitignore:98`).

---

## Credenciais de serviço (impressão e relay)

Referência completa: `docs/security/SERVICE_CREDENTIALS.md`. Nenhum comando
abaixo imprime segredo no terminal além da resposta única da criação/rotação —
redirecione a saída com cuidado e não a cole em log/issue.

### Composição (Home Server)

`PRINTER_SERVICE_KEY`, `RELAY_SERVICE_KEY` e `SERVICE_CREDENTIAL_TENANT`
**não** fazem parte dos arquivos Compose. Impressão e relay ficam no Desktop;
no Home Server cada computador recebe uma credencial individual. Sem essas
envs o seed não cria credencial alguma (fail-closed), e nenhum fallback para
`default` é aplicado a dispositivo.

### Registrar um computador (modo central)

```bash
curl -fsS -X POST "$CENTRAL_URL/admin/service-credentials/devices" \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"device_id":"loja-centro-01","scopes":["printer.agent","driver.relay"]}'
```

Instale a chave retornada em Configurações → Impressora → Credencial deste
computador (tipo “Dispositivo (central)”). Valide com um cupom de teste e com
uma posição do App do Entregador.

### Rotacionar (suspeita de vazamento ou troca de operador)

```bash
curl -fsS -X POST "$CENTRAL_URL/admin/service-credentials/devices/loja-centro-01/rotate" \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"grace_minutes":10}'
```

Janela de 0–120 min; `0` invalida a chave anterior na hora. Instale a chave
nova no app antes do fim da janela. Para os serviços semeados localmente:
`.../admin/service-credentials/print/rotate` e `.../relay/rotate`, instalando
cada chave na tela (tipo “Impressão (local)” / “Relay (local)”).

### Revogar (computador desativado)

```bash
curl -fsS -X POST "$CENTRAL_URL/admin/service-credentials/devices/loja-centro-01/revoke" \
  -H "Authorization: Bearer $ADMIN_TOKEN"
```

Efeito imediato (401), inclusive para uma chave ainda em janela de transição.
O seed de boot não reativa credencial revogada.

### Perda do `secrets.bin` (401 persistente)

1. Confirme fisicamente que a máquina é o dispositivo esperado.
2. `GET /admin/service-credentials` para localizar o `name`/prefixo (a chave
   nunca é devolvida).
3. Rotacione (acima) e instale a chave nova no app.
4. Valide impressão/relay. Não apague linhas de `service_credentials` e não
   relaxe autenticação para “restaurar o funcionamento”.

Diagnóstico: no modo local o backend registra
`service_credentials.seed.key_mismatch` quando a env não corresponde ao hash
registrado; no Desktop o worker/relay reporta “credencial de impressão
recusada” no estado local e na notificação.

## 5. Integrações: hash do token e cifra de `auth_config` (janela coordenada)

Migrations: `b3e7f1a5c9d2` (token só em hash + prefixo, remove `import_token`)
e `c4f9a2b7d1e6` (cifra `auth_config` em AES-256-GCM). Estratégia escolhida:
**Alternativa B — janela de manutenção coordenada**, porque a produção roda um
único backend (`BACKEND_WORKERS=1`) e a migration remove uma coluna lida pela
versão antiga. O boot da API não migra implicitamente; o `pg_deploy_gate.py`
executa o backup verificado e depois `alembic upgrade head` com o ambiente do
compose.

Pré-requisitos (sem executar sem autorização):

1. Gerar `INTEGRATION_AUTH_CONFIG_KEY` (base64 de 32 bytes), `METRICS_KEY`
   (segredo dedicado, independente do WhatsApp) e `AGENT_SERVICE_KEY`
   (base64url de 32 bytes, credencial de serviço de escopo `integration.agent`)
   e guardar apenas no ambiente/secrets do host — nunca no Git nem no banco:
   `python -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"`.
2. Fazer backup lógico verificado pelo gate (`pg_deploy_gate.py`) e confirmar
   que o dump tem `PGDMP` e hash registrado.
3. Confirmar que só existe uma instância do backend ligada ao banco.
4. Parar o backend antigo antes da migration (o schema novo não é compatível
   com o código antigo).
5. Rodar a migration pelo gate; confirmar `alembic current` = `c4f9a2b7d1e6`.
6. Subir somente a imagem nova; aguardar `healthy` dos 6 containers.
7. Validar: login admin (quando memberships corrigidas), listagem de
   integrações sem token/credencial, `POST /integrations/import` com token
   antigo continua aceito (backfill), `test-connection` com credencial cifrada,
   `GET /integrations/agent/credentials` com `X-GasFlow-Key` do agente
   (401 sem credencial / 403 com escopo errado / 200 com lease) e `/metrics`
   com `METRICS_KEY` (401 anônimo, 200 com a chave).

Rollback: restaurar o backup validado e subir a imagem anterior **juntos**
(nunca código novo sobre schema antigo nem código antigo sobre schema novo).
Um `alembic downgrade a9d4e2f7c1b0` restaura `import_token` com tokens novos
aletórios: os agentes precisam ser reconfigurados, pois o hash é irreversível.
O downgrade de `c4f9a2b7d1e6` exige a chave atual/anterior disponível.
Abortar se: health check falhar, login/pedido público quebrar, agente
configurado receber 401 ou qualquer segredo aparecer em log.
