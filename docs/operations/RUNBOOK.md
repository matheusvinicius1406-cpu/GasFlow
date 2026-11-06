# Runbook operacional — Home Server, backup e recuperação

Complementa `docs/home-server/OPERATIONS.md` (Gate 1) e
`docs/home-server/SECURITY_HARDENING.md`. Este documento cobre os cenários de
continuidade exigidos na finalização (§14) e registra, sem maquiar, o que não
pôde ser exercitado nesta execução.

> **Estado da evidência:** o Docker daemon desta máquina está parado. Iniciá-lo
> reativaria containers de projetos não autorizados (`gasflow`/e2e e `twenty`,
> ambos com `restart: unless-stopped`), o que a autorização proíbe
> explicitamente. Portanto **nenhum procedimento de runtime abaixo foi
> executado nesta sessão** — estão documentados e validados apenas na parte
> estática (`docker compose config`).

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
| Subida do stack e healthchecks reais | Docker daemon parado (ver aviso no topo) |
| Backup + restore executados | depende do stack |
| Pareamento/envio real do WhatsApp | número de teste dedicado (ação humana) |
| Túnel com Cloudflare Access | credenciais/domínio + Access configurado |
| Teste físico do APK 1.2.2 | aparelho Android por USB |
| Assinatura Authenticode do Desktop | certificado de code signing |
