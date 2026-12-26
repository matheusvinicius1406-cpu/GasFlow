# GasFlow Server — TLS estrito, CA interna e auditoria local (Onda 7)

- **Data:** 2026-12-25 (America/Belém, UTC-3)
- **Escopo:** `server-app/` (console operacional Electron)
- **Regra:** TLS nunca é desligado. Não existe `rejectUnauthorized: false`,
  `allowSelfSigned`, `NODE_TLS_REJECT_UNAUTHORIZED=0` nem instalação de CA
  feita automaticamente.

## 1. Situação

- O Caddy do Home Server (`deploy/home-server/Caddyfile`) usa `tls internal`
  (`local_certs`) e cobre os nomes `gasflow.home` e `$GASFLOW_LAN_IP` no SAN.
  `127.0.0.1` **não** está no SAN — por isso o endereço padrão do app passou a
  ser `https://gasflow.home`.
- A CA raiz fica no volume `gasflow-home-server_caddy_data` (fora do Git).
- **Atualização 2026-12-25 (finalização operacional):** CA pública exportada
  do Caddy em execução (`gasflow-caddy`) para
  `C:\Users\mathe\AppData\Local\GasFlow\caddy-root-ca.crt`;
  `GASFLOW_SERVER_CA_PATH` definido em `HKCU:\Environment`; CA já estava em
  `Cert:\CurrentUser\Root` (thumbprint `FED7EBC1EEA8F372665EFEFFC28A6BBBE22F9B0C`,
  `STORE_ACTION=NONE`). Validação real: `Invoke-WebRequest` e o probe do
  `server-app` retornaram HTTP 200 em `https://gasflow.home/health` e `/ready`,
  com TLS estrito (`rejectUnauthorized:true`). Rollback registrado em
  `C:\ProgramData\GasFlow\tls-ca-install.json`.
- O túnel público (Zrok) foi preservado intacto; nenhum arquivo de deploy,
  compose, Caddyfile ou tarefa agendada foi alterado.
  Detalhes: `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §7.

## 2. Como confiar na CA interna (sem bypass)

1. Exporte o certificado raiz público da CA do Caddy (somente `.crt`/`.pem`
   público, nunca a chave privada) para um caminho legível pelo usuário do app,
   por exemplo `%LOCALAPPDATA%\GasFlow\caddy-root-ca.crt`.
   Referência de exportação: `docs/home-server/HOME_SERVER_NETWORK.md`.
2. Defina a variável de ambiente do processo principal (usuário ou máquina):
   ```powershell
   setx GASFLOW_SERVER_CA_PATH "%LOCALAPPDATA%\GasFlow\caddy-root-ca.crt"
   ```
3. Configure no app o endereço coberto pelo certificado, por exemplo
   `https://gasflow.home`, com `gasflow.home` resolvendo para o IP da LAN no
   DNS/hosts.
4. Abra **Infraestrutura → TLS e conexão**. O cartão mostra URL, origem da
   confiança, timestamp, validade do certificado, latência, protocolo/cifra e
   o resultado da validação.

O carregamento é feito por `loadTrustedCa()` (`src/main/security.ts`): o PEM é
somado às raízes do sistema/Node (`buildStrictTlsOptions`), mantendo
`rejectUnauthorized: true` e a verificação de hostname (`checkServerIdentity`
padrão). Se o arquivo não existir ou não for PEM válido, o app informa o erro e
**não** cai para "aceitar qualquer certificado".

## 3. Mensagens de diagnóstico e o que fazer

| Mensagem | Significado | Ação |
|---|---|---|
| `CA interna não confiável — configure GASFLOW_SERVER_CA_PATH ou instale a CA.` | Cadeia não valida contra as raízes atuais | Exportar o PEM público da CA e definir `GASFLOW_SERVER_CA_PATH`; reiniciar o app |
| `Hostname fora do certificado — use o endereço coberto pela CA interna (ex.: gasflow.home).` | SAN não contém o host usado | Usar `https://gasflow.home` ou o IP LAN coberto |
| `Certificado expirado.` | `validTo` no passado | Renovar o certificado no Caddy (reinício controlado) |
| `Conexão HTTP em loopback — TLS não se aplica.` | Base URL `http://127.0.0.1` (permitido só em loopback para dev) | Usar HTTPS para acesso real |
| `Conexão recusada pelo servidor.` | Nada escutando no host/porta | Verificar stack sem reiniciar nada sem gate |

Instalar a CA no repositório de certificados do Windows (para navegador/outros
apps) **não** é necessário para o GasFlow Server (que usa o caminho acima) e
não deve ser feito sem autorização do proprietário.

## 4. Console operacional, RBAC, confirmação, lock e auditoria

- **Allowlist IPC** (`src/main/ipc.ts`): `server:status`, `server:overview`,
  `server:diagnostics`, `server:config:get`, `server:config:set`,
  `server:auth:status`, `server:auth:login`, `server:auth:logout`,
  `server:audit:list`. Não existe canal genérico, terminal, shell ou socket
  Docker.
- **RBAC**: a visão consolidada depende do backend real; o login administrativo
  usa o fluxo existente (`/api/auth/login`) e os tokens ficam cifrados pelo
  `safeStorage` no processo principal. Em `401`, o app tenta renovar uma única
  vez com o refresh token do cofre (`shouldAttemptSessionRefresh`); `403` não é
  renovado.
- **Confirmação**: a alteração do endereço na tela Configurações exige um passo
  explícito de confirmação ("Confirmar gravação").
- **Lock/cooldown/timeout**: `MutationGuard` serializa ações mutáveis por chave
  e aplica cooldown (`config:set` 1,5 s; login/logout 1 s), bloqueando clique
  duplicado/replay acidental; `withTimeout` limita cada operação de IPC.
- **Auditoria local**: `audit-log.jsonl` em `%APPDATA%/gasflow-server/`
  (append-only). Registra `app.ready`, `config.set`, `auth.login`,
  `auth.logout` com desfecho, ator e detalhe redigido. Nunca grava senha,
  token, header, cookie ou credencial em URL; a redação é defensiva
  (`redactAuditDetail`). A tela **Logs e diagnóstico** exibe as últimas 30
  entradas.

## 5. Endpoints públicos sem admin

`/health` e `/ready` são sondados sem `Authorization`. O header só é anexado a
`/api/admin/server/overview` (e nunca atravessa a ponte para o renderer). Há
teste estático garantindo que nenhuma chamada a `authHeader()` existe fora de
`probeOverview`.

## 6. Validação local executada (2026-12-25)

- `cd server-app; npm run typecheck` — OK.
- `npm test` — 32/32 (7 URL + 16 segurança/IPC/fonte + 9 TLS/auditoria/guard/auth).
- `npm run test:ui` — 21/21 (17 Dashboard + 4 indicadores TLS).
- `npm run test:overview` — 10/10.
- Fixtures de teste: certificados autoassinados efêmeros em
  `server-app/tests/fixtures/tls-fixture.cjs`, usados só para provar TLS
  confiável (CA somada), recusa de autoassinado sem CA e mismatch de hostname.

## 7. Pendências `[!]`

- **Resolvido em 2026-12-25:** CA pública exportada, path do processo
  configurado e `/health` + `/ready` validados contra o Caddy real com
  verificação de certificado e hostname (ver §1 e
  `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §7).
- `[!]` Build/instalador novo do GasFlow Server não foi gerado nesta onda
  (Smart App Control bloqueia NSIS sem Authenticode neste host); os testes
  usam o build TypeScript do processo principal/renderer em `dist/`.
- `[!]` O certificado do servidor para `gasflow.home` tem validade curta de
  12 h (renovado pelo Caddy); `curl.exe`/schannel exige `--ssl-no-revoke` por
  a CA interna não publicar CRL/OCSP. A verificação de cadeia/hostname não foi
  desligada.
- `[!]` Deploy/restart de produção não realizados.

## 8. Revalidação em 2026-12-26 (somente leitura)

- CA pública em `%LOCALAPPDATA%\GasFlow\caddy-root-ca.crt`: `CN=Caddy Local
  Authority - 2026 ECC Root`, SHA-256
  `09:D2:E6:D1:41:4D:DE:0E:C4:91:EF:D5:88:C3:85:28:86:33:0D:2A:4D:71:49:F3:1D:B9:B0:58:6E:FF:A4:98`,
  válida até 2036-10-27.
- `curl.exe --ssl-no-revoke https://gasflow.home/health` → 200 (`healthy`);
  `/ready` → 200 (`database`, `redis`, `whatsapp` = `ok`); Node `https` com
  `ca` e `rejectUnauthorized:true` → 200 em `/health` e `/ready`.
- `docker compose -p gasflow-home-server -f docker-compose.prod.yml -f
  docker-compose.homeserver.yml -f docker-compose.home-server.yml --env-file
  .env.production config --quiet` → exit 0.
- Zrok público `https://gasflow-server.shares.zrok.io/` e `/health` → 200.
  Nenhum serviço reiniciado; nenhum Caddyfile/certificado alterado.

## 9. Terceiro ciclo — 2026-12-26 (10:21–11:40 UTC-3)

- Reconfirmado o smoke read-only com Node `https` e `ca` da CA pública,
  `rejectUnauthorized: true`, SNI/Host `gasflow.home` → `/`, `/health` e
  `/ready` 200. Sem SNI/Host válido o Caddy aborta o handshake
  (`TLSV1_ALERT_INTERNAL_ERROR`), conforme `default_sni` do Caddyfile.
- `curl -s -m 15 -o /dev/null -w '%{http_code}' https://gasflow-server.shares.zrok.io/`
  → 200.
- `docker compose -f docker-compose.prod.yml -f docker-compose.home-server.yml
  --env-file .env.production config -q` → exit 0.
- Nenhum Caddyfile, certificado, container ou ACL foi alterado neste ciclo;
  TLS/CA permanecem como acima.
