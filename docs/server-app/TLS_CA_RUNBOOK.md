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
- A CA raiz fica no volume `gasflow-hs-lab_caddy_data` (fora do Git). Exportar
  e instalar essa CA no Windows/host é uma ação de infraestrutura que **não**
  foi executada nesta onda: depende de autorização explícita do proprietário.
- O túnel público (Zrok) foi preservado intacto; nenhum arquivo de deploy,
  compose, Caddyfile ou tarefa agendada foi alterado.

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

- `[!]` Validar o app contra o Caddy real e instalar/configurar a CA no host
  exige ação no host e autorização do proprietário (não executado).
- `[!]` Build/instalador novo do GasFlow Server não foi gerado nesta onda
  (Smart App Control bloqueia NSIS sem Authenticode neste host); os testes
  usam o build TypeScript do processo principal/renderer em `dist/`.
- `[!]` Deploy/restart de produção e push não realizados.
