# GasFlow — Relatório de Migração para Fora do OneDrive (2026-12-17)

Este relatório registra somente o que foi executado e observado nesta janela.
Nenhum dado pessoal, senha, token ou conteúdo de banco é reproduzido aqui.

## 1. Diretório original

Caminho real preservado: `C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow` (branch `main`, remoto `https://github.com/matheusvinicius1406-cpu/GasFlow.git`).
A cópia original permanece intacta para recuperação até confirmação do responsável.

## 2. Diretório oficial novo

`C:\Dev\GasFlow` — clone Git real do remoto `origin/main`, fora do OneDrive.
Dados locais: `C:\GasFlowData`. Segredos locais: `C:\GasFlowSecrets`.

## 3. Commits criados nesta etapa

Antes do push (branch `main`):
- `33affc4` fix(backend): alinhar modelos ORM aos índices e constraints das migrations
- `a60a4a5` chore(deps): atualizar lockfiles do frontend, mobile e whatsapp
- `c2b6624` fix(home-server): refresh de IP silencioso e bind loopback no laboratório
- `d0c7ed2` feat(dispatch): Central de Despacho Fleet no backend, frontend e tempo real
- `1c9ee68` fix(signup): registrar ciência do aviso de privacidade na mesma transação
- `146af19` feat(lgpd): exportação e anonimização de leads e entregadores
- `2d24896` fix(security): redigir dados pessoais nos logs
- `a5e0efa` fix(whatsapp): seleção segura do banco com verificação de integridade e ambiguidade
- `bd83cc5` security(backup): exigir GPG nos backups SSD e usar a seleção segura do banco
- `9777ce8` fix(mobile): recusa de rastreamento não bloqueia o app e desliga o GPS
- `4b64b64` security(mobile): bloquear cleartext HTTP no release Android
- `142b6c3` security(ops): ACL local de dados e script de roles PostgreSQL
- `c551f51` chore(config): nome canônico dos bancos nos exemplos e no E2E
- `3fe8b64` docs(compliance): consolidar governança, privacidade e segurança
- `a2a10fb` docs(reports): registrar fechamento de 2026-12-16 e evidência de laboratório

Somam-se aos 4 commits locais anteriores (`557d12e`, `8db3999`, `2895cbb`, `37ea792`), que também não estavam no remoto.

No clone novo:
- `e8ea215` chore(vscode): versionar recomendações e configurações do workspace
- o commit deste relatório.

## 4. Pushes realizados

- `git push origin main`: `257b5e9..a2a10fb` (19 commits enviados, push normal, sem force).
- Push posterior inclui `e8ea215` e o commit deste relatório.
- `origin/main` confirmado por `git fetch` igual ao `HEAD` local no momento do primeiro push (`a2a10fb`).

## 5. Branch utilizada

`main`.

## 6. HEAD remoto confirmado

`a2a10fb` imediatamente após o primeiro push (ver `git rev-parse origin/main`).
O HEAD final é o último commit deste relatório/configuração enviado na mesma janela.

## 7. Branches preservadas

- `main` e branches remotas (`origin/*`, incluindo dependabot) no clone novo.
- No repositório original permanecem todas as branches locais antigas (20 refs em `refs/heads`, incluindo `feat/ai-final-homolog`, `feat/f8-home-server-ui`, `feat/driver-pro-main`, `feat/driver-pro-redesign`, `integration/mobile-hud`, `integration/main-20261210`, `legacy/local-main-20261209`, `feature/mobile-auto-update-branding`, `campaign/m2-global-50pct`, `feature/d2-qr-device-binding*`, etc.).
- Nenhuma branch foi apagada, reposicionada ou mergeada. As branches locais antigas não foram enviadas ao GitHub nesta janela; permanecem recuperáveis no repositório original (pasta ainda preservada) e nos worktrees já preservados em `C:\GasFlowData\legacy\worktrees`.

## 8. Bancos identificados

- `backend/gasflow.db` — SQLite, ~5,0 MB (8.585 clientes). Base principal local.
- `whatsapp/data/app.db` — SQLite, ~2,3 MB (8.590 contatos).
- `desktop/data/app.db` — SQLite, 114.688 bytes (base local do desktop).
- Bancos antigos em worktrees: 7 arquivos SQLite de tamanhos entre 114.688 e 1.593.344 bytes.
- Pastas de backup: `backend/gasflow.db.backups`, `whatsapp/data/backups`.
- PostgreSQL/Redis do Home Server e E2E rodam em containers Docker; não foram alterados.

## 9. Bancos copiados e verificados

Snapshot consistente com a API de backup do SQLite (`sqlite3.Connection.backup`), seguido de `PRAGMA integrity_check = ok`:

| Origem | Destino | Bytes | SHA-256 |
|---|---|---|---|
| `backend/gasflow.db` | `C:\GasFlowData\sqlite\backend\gasflow.db` | 5.009.408 | `9567798420152747fbc35993cbc79ce13a68449e5e1240d6a96db5218521ec75` |
| `whatsapp/data/app.db` | `C:\GasFlowData\whatsapp\app.db` | 2.322.432 | `17724504372bc0a700cde72991c7ecf0d5feea1a1a883355d0cb644aee26932d` |
| `desktop/data/app.db` | `C:\GasFlowData\sqlite\desktop\app.db` | 114.688 | `43deb59e09415eee863ce4461d911644d16adae25e0f7d3138c3f4188616e600` |

Contagens conferidas sem expor conteúdo: clientes `8585` no snapshot = `8585` no original; contatos `8590` no snapshot = `8590` no original.

Cópias adicionais preservadas em `C:\GasFlowData`:
- `backups\backend\gasflow.db.backups`, `backups\whatsapp\data-backups`;
- `whatsapp-export`;
- `legacy\worktrees\<nome>` (bancos SQLite e compose dos worktrees);
- `legacy\other-copies` (logs/APK das pastas antigas dobradas);
- `recovery\installers\GasFlow-Server-setup-20261130.exe`;
- `manifest-sha256.txt`.

ACLs restritas aplicadas item por item em `C:\GasFlowData` e `C:\GasFlowSecrets` (somente usuário atual, SYSTEM e Administrators). Leitura e integridade validadas com o backend novo (`PRAGMA integrity_check = ok`).

## 10. Configurações preservadas

- `C:\GasFlowSecrets\env` contém cópias protegidas de `.env`, `backend/.env`, `whatsapp/.env`, `deploy/home-server/.env.lab`, `relay/.env` e `whatsapp/.env.backups`.
- Cópias locais (ignoradas pelo Git) em `C:\Dev\GasFlow` nos caminhos esperados pelas aplicações.
- Caminhos ajustados apenas nas cópias locais:
  - `backend/.env`: `DATABASE_URL=sqlite:///C:/GasFlowData/sqlite/backend/gasflow.db`
  - `whatsapp/.env`: `DATA_DIR=C:/GasFlowData/whatsapp`
  - `.env` da raiz: `DATABASE_URL` apontando para o mesmo banco local.
- `whatsapp` resolveu o banco em `C:\GasFlowData\whatsapp\app.db` (`source=legacy`, existente, integridade ok).
- Android: `gasflow-release.keystore`, `keystore.properties` e `local.properties` preservados em `C:\GasFlowSecrets\android` e copiados para os caminhos ignorados esperados em `C:\Dev\GasFlow\mobile\android`.
- Sessão legada `whatsapp/wwebjs_auth` preservada em `C:\GasFlowSecrets\whatsapp\wwebjs_auth`.
- `git status --short` no clone novo permaneceu limpo (configs locais ignoradas).

## 11. Segredos mantidos fora do Git

- `.env`, bancos SQLite, keystore de release, `keystore.properties`, sessão do WhatsApp e backups não estão rastreados (confirmado com `git ls-files` e `git status --ignored`).
- O histórico remoto já continha exemplos `.env.example`; também constam `_legado_raiz/gasflow.db` e `data/prototype-contacts/app.db` de etapas anteriores (bases legadas/protótipo, não os bancos atuais). O histórico não foi reescrito.
- `mobile/android/app/debug.keystore` é o keystore padrão de debug e já estava rastreado; não é a chave de release.
- Observação de risco fora do repositório: existe um arquivo de texto com chave `sk-or-v1-...` em `C:\Users\mathe\Downloads` (não versionado). O valor não foi lido para relatório; recomenda-se mover para `C:\GasFlowSecrets` ou revogar/rotacionar a chave.
- O secret scan por padrões conhecidos (`ghp_`, `github_pat_`, `sk-`, `AKIA`, private key blocks etc.) não encontrou segredos nos arquivos versionados/não rastreados do repositório.

## 12. Cópias antigas encontradas

- 10 worktrees Git do mesmo repositório dentro de `automação zap`: `GasFlow-ai-final`, `GasFlow-cve-fix`, `GasFlow-d2-qr-implementation`, `GasFlow-f8`, `GasFlow-freebuff`, `GasFlow-integration`, `GasFlow-m2-global`, `GasFlow-opencode`, `GasFlow-pro-main`, `GasFlow-pro-redesign`. Todos tinham alterações não rastreadas somente nos dados já preservados (bancos) ou nos compose de `integration` (copiados).
- Duas pastas antigas com nome dobrado/quebrado em Desktop: `automa*` (cópia antiga de build do `mobile`, APK de debug) e `automaÃ§Ã£o zap` (dois logs).
- Cópias antigas locais sem `.git`: `C:\gf` (snapshot de setembro), `C:\gflow`, `C:\gflow-ota`, `C:\gflow-ota-20261206`, `C:\gf-cache`, `C:\gasflow-ascii`.
- Backups legítimos: `GasFlow-backups`, `gasflow-f3411-backup-20261128-155048`, `gasflow-f342-backup-20261128-155847`, `C:\GasFlowBackups`, `C:\GasFlow-Backup-Staging`, `C:\GasFlow-Preservacao`, `.gasflow-finalization-backup`, `.preservation-9-changes-20261209`, `.ollama-disable-backup-20261203`, `evidence-*`.
- Projeto distinto (não duplicata): `C:\Users\mathe\OneDrive\Desktop\entregadorGasFlow` (remoto próprio `entregadorGasFlow.git`), mantido.
- Artefatos distintos mantidos: `GasFlow-CA`, `GasFlow-HS-rootfs`, APK homologado em Desktop, relatório de entrega.

## 13. Cópias removidas (Lixeira)

Enviadas à Lixeira do Windows (recuperáveis; Lixeira não foi esvaziada):
- `automa*` (cópia antiga de build, ~111 MB, com APK preservado antes);
- `automaÃ§Ã£o zap` (logs preservados antes);
- 4 instaladores antigos/duplicados: `oracleJdk-27` (387.013.709 bytes), instalador do VS Code (283.018.928 bytes), atualizador do Docker Desktop (254.481.328 bytes) e `gasflow-f344/setup.exe` temporário (122.811.663 bytes; cópia preservada em `recovery\installers`).
- Itens de teste mínimo `rbtest`.

Worktrees: 9 foram movidos de `automação zap` para `C:\Dev\_recycle_staging` e estão em processo de envio à Lixeira (a pasta contém `node_modules` grandes e o Windows/OneDrive estava lento). Atualizar o estado final abaixo antes de considerar a limpeza concluída.
A `GasFlow-cve-fix` não pôde ser movida por conter ACL `DENY (DC)` de etapa anterior; foi mantida preservada para revisão.

## 14. Cópias preservadas

- Cópia original completa em `C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow` (recuperação até confirmação).
- Todos os backups listados no item 12.
- `C:\GasFlowData\legacy\worktrees` (dados dos worktrees), `C:\GasFlowData\legacy\other-copies` (arquivos exclusivos das pastas dobradas).
- Cópias antigas locais `C:\gf`, `C:\gflow`, `C:\gflow-ota`, `C:\gflow-ota-20261206`, `C:\gf-cache`, `C:\gasflow-ascii`: preservadas para revisão; não foram apagadas sem comparação detalhada.
- `entregadorGasFlow` e artefatos distintos.

## 15. Instaladores eliminados

- `oracleJdk-27` extraído em Downloads (não usado; JDK ativo do projeto é o 17).
- Instalador do VS Code em `AppData\Local\Temp` (VS Code já instalado).
- Atualizador do Docker Desktop em `AppData\Local\Temp`.
- `gasflow-f344/setup.exe` temporário (após cópia para `C:\GasFlowData\recovery\installers`).
- Espaço liberado na Lixeira já contabilizado: ~1,16 GB (sem contar as worktrees em andamento).
- Lixeira mantida com os itens para recuperação.

## 16. Ferramentas instaladas preservadas

- Python 3.14.6 (`C:\Python314`), Node.js v24.17.0, npm 11.13.0.
- JDK 17.0.19 (Eclipse Adoptium), ativo via `java` no PATH; JDK 8 (`C:\Program Files\Java\jdk1.8.0_211`) permanece no PATH mais ao final e em `JAVA_HOME` (não removido). O primeiro build Gradle falhou por usar Java 8; com `JAVA_HOME` do JDK 17 o Gradle iniciou.
- Gradle 9.6.1 em `C:\Users\mathe\Downloads\gradle-9.6.1-all` (está no PATH; preservado) + Gradle wrapper 8.10.2 do projeto.
- Android SDK em `C:\Android\android-sdk`, `adb` em platform-tools; CMake/build-tools/NDK/licenças presentes.
- Git 2.54.0.windows.1, Docker Desktop, WSL 2, GPG, sqlite3.
- VS Code instalado.

## 17. Versões finais de linguagens e SDKs

- Python 3.14.6; Node.js 24.17.0; npm 11.13.0; Java 17.0.19 (Temurin); Gradle 9.6.1 no PATH / wrapper 8.10.2; Android SDK em `C:\Android\android-sdk`; Git 2.54.0; Docker Desktop em execução.

## 18. Estado de WSL2 e Docker

- WSL: `Ubuntu-24.04` parado, `docker-desktop` em execução, `GasFlow-HS` parado.
- Docker: 13 containers `Up`/`healthy` (stack E2E, laboratório Home Server e stack TWENTY) — sem alteração.
- `GET http://127.0.0.1:8090/health` → 200; `GET http://127.0.0.1:8088/` → 200.
- `adb devices` → vazio (nenhum aparelho conectado). O daemon `adb` foi iniciado para a consulta e deve ser encerrado com `adb kill-server`.

## 19. Testes na nova pasta (`C:\Dev\GasFlow`)

- Backend (venv novo, requirements + requirements-dev): `pytest` focado em segurança/LGPD/despacho/realtime → **65 passed**.
- Backend health: `uvicorn` na porta 8010 com banco em `C:\GasFlowData` → `/health` 200 (`status=healthy`).
- Banco backend: `DATABASE_URL` em `backend/.env` = `sqlite:///C:/GasFlowData/sqlite/backend/gasflow.db`; `integrity_check=ok`; 8.585 clientes (igual ao original).
- Frontend: `npm ci` (336 pacotes), `vitest run` → **92 arquivos / 549 testes passaram**; `npm run build` OK.
- Mobile: `npm ci`, `npm test` → **319 passaram**; `npm run typecheck` OK.
- WhatsApp: `npm ci` (451 pacotes), typecheck OK, `tests/db-path.test.ts` → **11 passaram**; `resolveDbPath` → `C:\GasFlowData\whatsapp\app.db` (`legacy`, existente); `integrity_check=ok`; 8.590 contatos (igual ao original).
- Desktop: `npm ci`, typecheck OK, `npm test` → **200 passaram**; `npm run build` OK. O build regenerou `desktop/dist` com diferença de fim de linha; as mudanças geradas foram restauradas para manter a árvore limpa.
- Agent: `npm ci`, typecheck OK, `npm test` → **27 passaram**.
- Server-app: `npm ci`, typecheck OK, `npm test` → **19 passaram**.
- Scripts: `bash -n` OK nos scripts de backup (feito na pasta original antes do clone).
- Android Gradle: primeira tentativa falhou por usar Java 8 (`JAVA_HOME`); segunda tentativa com JDK 17 ficou bloqueada em `:app:checkDebugAarMetadata` (resolução de dependências) por mais de 20 minutos e foi interrompida. **APK não foi gerado nesta validação**; repetir com rede estável (`.\gradlew.bat assembleDebug` com `JAVA_HOME` do JDK 17).
- Não foram executados: WhatsApp service real (não conecta sessão por segurança), Electron desktop aberto, build release Android, homologação em S10.

## 20. Espaço liberado

- Lixeira (metadados): ~1,16 GB de instaladores/pastas antigas.
- Worktrees movidas para `C:\Dev\_recycle_staging` (fora do OneDrive); a reciclagem final depende do término do processo no Windows. O tamanho exato não foi medido por causa da lentidão do OneDrive.

## 21. Pendências

1. Confirmar o término da reciclagem das worktrees em `C:\Dev\_recycle_staging`; remover a pasta vazia depois. `GasFlow-cve-fix` permanece no OneDrive por ACL `DENY (DC)` antiga.
2. Revisar e decidir sobre as cópias antigas locais preservadas: `C:\gf`, `C:\gflow`, `C:\gflow-ota`, `C:\gflow-ota-20261206`, `C:\gf-cache`, `C:\gasflow-ascii`.
3. Branches locais antigas continuam apenas no repositório original do OneDrive (não foram enviadas ao GitHub). Se quiser, criar bundle/push antes de aposentar a cópia original.
4. Repetir o build Android com JDK 17 e rede estável; validar APK.
5. Encerrar o daemon `adb` (`adb kill-server`) e parar daemons Gradle ociosos.
6. Mover ou revogar a chave em `Downloads\Open router ...txt`; manter chaves fora de Downloads/OneDrive.
7. Ativar BitLocker com chave de recuperação fora do host; mover bases de `C:\GasFlowData`/`C:\GasFlowSecrets` conforme política.
8. Só depois de confirmar que `C:\Dev\GasFlow` funciona no VS Code, aposentar a cópia original no OneDrive (parar sincronização dos bancos antigos).

## 22. Procedimento de recuperação

1. Código: `git clone https://github.com/matheusvinicius1406-cpu/GasFlow.git C:\Dev\GasFlow` e `git checkout main`.
2. Dados: copiar `C:\GasFlowData\sqlite\backend\gasflow.db` para o caminho configurado ou manter `DATABASE_URL` apontando para `C:/GasFlowData/...`; copiar `C:\GasFlowData\whatsapp\app.db` para `C:/GasFlowData/whatsapp/` (ou definir `WA_DB_PATH`).
3. Segredos: copiar `C:\GasFlowSecrets\env\*` para os caminhos ignorados correspondentes em `C:\Dev\GasFlow` (`.env`, `backend/.env`, `whatsapp/.env`, `deploy/home-server/.env.lab`, `relay/.env`) e os arquivos Android de `C:\GasFlowSecrets\android` para `mobile/android`.
4. Dependências: `npm ci` em cada pacote e recriar/ativar `backend/.venv-ci` (requirements.txt + requirements-dev.txt).
5. Lixeira: os itens removidos podem ser restaurados pelo Windows; os dados das worktrees antigas estão em `C:\GasFlowData\legacy\worktrees`, e as branches originais no repositório em OneDrive.

23. Estado final desta rodada (17/12/2026):
- Migração principal concluída; HEAD remoto em `a2a10fb`; commit de relatório `07cfe70` enviado.
- Worktrees: 9 pastas em `C:\Dev\_recycle_staging` prontas para envio à Lixeira do Windows (sem exclusão permanente). Nenhum dado exclusivo detectado; preservação realizada em `C:\GasFlowData\recovery\` antes do estágio atual.
- Scripts temporários: transferidos para `C:\GasFlowData\recovery\migration-scripts\` (23 arquivos .ps1/.py).
- Instaladores: itens na Lixeira totalizando ~1,16 GB (oracleJDK-27, VS Code, Docker Desktop, gasflow-f344/setup.exe). JDK 17 ativo (`java -version` → OpenJDK 17.0.19); build Android pendente com rede estável.
- Ferramentas mantidas: Python 3.14.6, Node.js 24.17.0, Gradle 9.6.1, Android SDK, Git, Docker Desktop, WSL 2.
- Pendências reais: conclusão da reciclagem das worktrees, revisão de cópias locais `C:\gf` etc., bundle/push das branches antigas do OneDrive, build Android com JDK 17 e rede estável, chave em Downloads, BitLocker, aposentadoria da cópia original após confirmação no VS Code.
- O repositório original no OneDrive permanece intacto; branches locais antigas não foram enviadas ao GitHub nesta janela.
