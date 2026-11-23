# GASFLOW — Painel de Progresso

**Última atualização:** 16/11/2026 (local) — M2.27 — **runtime migrado de vez para ext4** (fim da dependência do OneDrive), borda restaurada após troca de rede do host, guarda de IP no autostart, backup e **restauração isolada 12/12** e documentação operacional final
**Missão:** M2 — avanço global a partir da linha de base 10/11 (revalidação 11/11 + runtime real 11/11 + M2.16)
**Base:** apenas evidências verificadas. Trabalho implementado sem teste **não** conta como marco concluído.

## Painel

| Trilha | % | Barra (10 segmentos) | Marcos |
|---|---:|---|---:|
| Home Server | **90%** | `█████████░` | 9 / 10 |
| Cloudflare Tunnel | **30%** | `███░░░░░░░` | 3 / 10 |
| Driver App | **10%** | `█░░░░░░░░░` | 1 / 10 |
| **Geral do GasFlow** | **43,3%** | `████▎░░░░░` | média das 3 trilhas |

- `█` = marco concluído (10 p.p.).
- `▋` = fração de 6,7 p.p. usada só no consolidado (26,7% não é múltiplo de 10).
- Cada trilha vale 10 marcos × 10 p.p. O geral é a média simples: `(90 + 30 + 10) / 3 = 43,3%`.

### O que mudou nesta atualização (16/11 — M2.27)

- **Runtime saiu do OneDrive (fim de uma pendência antiga):** o único acoplamento era o symlink `/opt/gasflow` → `/mnt/c/...`. O `.env.lab` (gitignored) vivia só na árvore do OneDrive; foi copiado para `/srv/gasflow-native` com hash idêntico (`c0ccfc85…`) e o symlink foi virado num rename atômico. `docker compose config` com a árvore ext4 resolve com **0 ocorrências de `/mnt/c`**; todos os bind mounts (Caddyfile, monitoring, dashboards) apontam para ext4.
- **Incidente real durante o corte, e o conserto:** o host **saiu do cabo** (192.168.0.156) e passou ao Wi-Fi (10.63.59.199) no meio da recriação do Caddy, que morreu com `cannot assign requested address` — a stack "convergiu" com 11 containers e a borda morta. Diagnóstico, correção do `GASFLOW_LAN_IP` com backup e reemissão do certificado (SAN `10.63.59.199`, `ssl_verify_result=0`) devolveram HTTPS 200.
- **Guarda de IP no autostart:** `start-lab-stack.sh` agora reconcilia `GASFLOW_LAN_IP` com o IP real do host **antes** do `up`, com backup em `/var/backups/gasflow-lab/config/`. Testado com o valor obsoleto de propósito: o journal registra o re-apontamento e a stack converge sozinha.
- **Restart controlado:** 12 containers, 0 unhealthy, Caddy e cloudflared de pé em **268 s** (todos os healthchecks).
- **Backup e restauração revalidados:** dump novo de **273.896 B**, SHA-256 conferido, 77 tabelas; restauração em banco descartável com **12/12 comparações OK** (tabelas, constraints, PKs, FKs, índices, sequences, alembic `d2_002`, linhas de clients/orders/products).
- **Achado de desempenho:** o disco commita a **~1,5 s por DDL** (medido: 20 `CREATE TABLE` = 30,4 s com `synchronous_commit=on`, 0,217 s com `off`). O dump tem ~650 DDL, então um restore completo leva **~9 min**. Documentado com o comando de restore rápido para banco descartável.
- **Cloudflare:** conector segue estável (0 restarts, 4 conexões QUIC, `bindings_0.0.0.0 = 0`), mas publicar hostname continua **bloqueado**: sem domínio ativo, sem `CLOUDFLARE_API_TOKEN`/`cert.pem` e sem autorização para alterar DNS público.
- **Percentuais:** **não sobem**. O método é 10 marcos × 10 p.p., e nenhum marco novo fechou — HS-8 (cliente externo na LAN) segue bloqueado pela regra de firewall que exige autorização, e HS-9 (cópia off-host) pelo SSD `D:` intermitente. O trabalho desta operação eliminou uma pendência estrutural (runtime no OneDrive) e produziu evidência nova, sem inventar ponto.

### O que mudou nesta atualização (16/11 — M2.25–M2.26)

- **As "2.000 alterações" foram explicadas, não apagadas.** O `git status` da worktree `GasFlow-m2-global` somava **1.878 entradas: 1.295 tracked + 583 untracked**. Dessas, **518** eram `backend/.pip-bootstrap` (artefato gerado) e **1.253 dos 1.295 arquivos "modificados" diferiam apenas em fim de linha (CRLF)** — a campanha roda sem `.gitattributes` com `core.autocrlf=input`. Ignorando CR, a mudança real é **42 arquivos, 1.649 inserções e 138 remoções**. Milhares de linhas nunca foram milhares de arquivos.
- **Migração para ext4 concluída e verificada.** A cópia de desenvolvimento passou a ser `/srv/gasflow-native` (ext4 em `/dev/sdd`, 992 GB livres) na branch `campaign/m2-global-50pct`, HEAD `599e2d3`. A equivalência foi medida por conteúdo normalizado: **1.358 arquivos idênticos, 1 divergente e 1 ausente por decisão**. O divergente é `whatsapp/accounts.py` (o clone trata `httpx.TimeoutException` além de `ConnectError`, com backup `.orig` do original). O ausente é `deploy/home-server/.env.lab.broken-m223`, um arquivo de ambiente que **não** deve ser versionado.
- **O gargalo de I/O era o runtime, não o pytest.** `findmnt -T /opt/gasflow` mostra `/mnt/c` (**9p/drvfs**) — o `/opt/gasflow` é um symlink para dentro do OneDrive, e é de lá que o Caddy lê o `Caddyfile`. É a mesma causa do travamento em 30% com estado `D`.
- **Suíte completa FECHOU no ext4.** `python -m pytest tests/ -q` → **2766 passed, 30 skipped, 0 failed em 699,78 s (11m39s)**, com `TMPDIR` em tmpfs. No OneDrive a mesma suíte travava em 30%. As duas falhas históricas (`test_seed_does_not_overwrite_a_registered_key` e o contrato `MobileVersionInfo`/`mobileUpdate.ts`) estão incluídas no verde — reconfirmadas isoladamente (**2 passed**).
- **Consolidação Git local: 12 commits temáticos** na branch `consolidation/m2-25-26`: home-server (overlays e scripts), probes M2.17/M2.19, cloudflare (token por arquivo), QR de vinculação, logging global, otimizador, entregas/tenant, mobile, desktop, docs. Nada foi enviado a remoto; o OneDrive permaneceu intacto.
- **Home Server revalidado com CA interna, sem `curl -k`:** HTTPS por LAN `200` com `Verify return code: 0`, TLS 1.3, SAN `192.168.0.156`, HSTS; API com **200/401/401** em quatro rotas; WebSocket **101 + `connected`/`tenant:default` + `pong`**, e token inválido recusado com 403. **21 PASS / 0 FAIL**.
- **Recuperação comprovada:** `systemctl restart gasflow-lab-stack.service` → **12/12 containers saudáveis em 396 s**, 77 tabelas, `d2_002`, HTTPS 200, login 200, WS 101. O conector do túnel **não** foi reciclado nesse restart, então a reconexão foi provada à parte: `docker restart` do conector → **4 conexões QUIC re-registradas em 38 s** (connIndex 0–3, gig02/gig09/gig11), 0 fatais.
- **Cloudflare Tunnel:** imagem fixada `2026.11.0`, 0 restarts, token 185 B em `440 root:65532`, montado **somente leitura**, **ausente de env/Cmd/Args e dos logs**, redes `edge` (interna) + `tunnel_egress`, **nenhuma porta publicada**. O marco 8 fecha: com o túnel **ativo**, nada interno está exposto. O preflight do repositório foi corrigido (ainda cobria o desenho antigo por `TUNNEL_TOKEN` em ambiente) e agora dá **18 PASS / 0 FAIL**.
- **O que NÃO fechou:** acesso por um **segundo dispositivo** na LAN (não há regra inbound 443 no Windows Defender nem no firewall Hyper-V — aplicar exige autorização), **backup off-host** (o SSD `D:` montou por instantes e voltou a cair (`/mnt/d` responde "No such device"; sinal de instabilidade física); o dump local de hoje saiu com 272.712 B, 77 tabelas com dados e SHA-256), e **domínio/DNS/Access** (sem domínio ativo e sem `cert.pem`/API token, o gerenciamento DNS é impossível daqui).
- **Percentuais:** Home Server **90%** (9/10 — HS-10 fecha com a suíte verde; HS-8 segue parcial por falta de cliente externo real), Cloudflare **30%** (marcos 2, 3 e 8), Driver App **10%** (intocado por escopo). Geral **43,3%**.

### O que mudou nesta atualização (15/11 — M2.24)

- **Home Server estava CAÍDO e voltou — causa raiz identificada.** O `deploy/home-server/.env.lab` operacional havia sido sobrescrito em 14/11 18:45 com **29 bytes e uma única variável** (`GASFLOW_LAN_IP`). Sem as credenciais obrigatórias, o `docker compose` abortava e o unit ficava em loop `activating`; 12 dos 13 containers morreram no desligamento sujo. Não havia backup em lugar nenhum (nem `D:`, nem git, nem `/root`).
- **Ambiente reconstruído com prova de equivalência.** O arquivo foi refeito a partir do `Config.Env` dos containers que operaram (39 chaves, 3.203 bytes, modo 600), **sem template e sem placeholder**, e comparado com a configuração resolvida do Compose: **61 valores, 0 divergências**. O arquivo destruído ficou preservado como `.env.lab.broken-m223`.
- **Mirrored comprovado (e o `.wslconfig` está no lugar certo).** O arquivo real é `C:\Users\mathe\.wslconfig` — a evidência da M2.23 apontava o caminho do repositório, errado. Prova: o WSL enxerga as **mesmas interfaces físicas do Windows com os mesmos MACs** (`eth2`=Wi-Fi `b0:7d:64:51:49:9c`, `eth1`=Realtek, `eth0`=VirtualBox), mesma gateway (192.168.0.1) e mesma métrica (35). O `192.168.0.156` **não é NAT**: é o IPv4 real da interface Wi-Fi.
- **HTTPS pela LAN ativado e validado.** Overlay trocado de `.lab.tls.yml` (loopback 8443) para `.lan.yml` no repositório, nos scripts instalados e na unit; ativação **cirúrgica** (`up -d --no-deps caddy` — só o Caddy foi recriado). Caddy em `192.168.0.156:443` e `127.0.0.1:443`, TLS 1.3, **SAN = 192.168.0.156**, CA interna preservada (hash idêntico), HSTS + cabeçalhos, `Server` removido. **Nenhum `curl -k`.**
- **API e WebSocket homologados pelo caminho novo** (LAN → Caddy → nginx → backend): `pass=21 fail=0` — login 200, rota autenticada 200/401/401, `/metrics` 404 na borda, WebSocket **101** + welcome `tenant:default` + `ping`→`pong`, token inválido 403.
- **Cloudflare Tunnel sobe de 0% para 20%.** O conector roda com 0 restarts e **4 conexões QUIC registradas** nos edges, token via `--token-file` (arquivo 440 root:65532, read-only, nenhum token em env/Cmd) e autostart pelo passo 4 do script oficial — confirmado no restart controlado. Os 8 marcos restantes dependem de **domínio + Access + hostname**.
- **Recuperação comprovada:** `systemctl restart gasflow-lab-stack.service` → parada ordeira, **12/13 em 5 min 54 s**, túnel reconectado sozinho e `lan_e2e` de novo 21/21.
- **Backup de 15/11 executado** (após 5 falhas esperando um PostgreSQL saudável — comportamento correto): dump de **271.373 bytes**, **77 tabelas**, SHA-256, bundle semanal e retenção. ⚠️ **Regressão:** o SSD `D:` não está conectado, então o backup **não está off-host** hoje.
- **As duas falhas históricas da suíte estão VERDES**: `TestBootSeed` (2 passed — o teste fica em `test_service_credentials.py`, não em `test_desktop_migrations.py`) e o contrato `MobileVersionInfo`/`mobileUpdate.ts` (10 passed; a API tem exatamente os 5 campos da interface).
- **Suíte completa NÃO fechou (gate aberto):** travou em 30% em estado **`D`** (I/O do drvfs/9p sobre OneDrive — mesmo modo de falha do `pytest-full-m2-17.hung.log`), com 1 s de CPU em 8 min. HS-10 segue PARCIAL; o "2759 passed" de 13/11 não é usado como substituto.
- **Percentuais:** Home Server **80%** (HS-8 e HS-10 parciais, sem inflar), Cloudflare **20%**, Driver App **10%**, geral **36,7%**. Relatório: `evidence-home-server-cloudflare-final-20261115/RELATORIO_FINAL_HOME_SERVER_CLOUDFLARE.md`.

### O que mudou nesta atualização (14/11 — M2.20)

- **Disponibilidade do entregador corrigida no app**: o endpoint existia só em `/api/v1/driver/availability`, que não aceita o token de `/auth/login`. Agora há `POST /driver/availability` atrás de `require_driver` (escopo `ctx.tenant_id`/`ctx.driver_id`), consumido por `setDriverAvailability` e por um toggle na `RouteTodayScreen` (o estado vem de `/driver/me`; sem conexão o app não inventa pausa). 4 testes novos de backend (**16 passed** no arquivo), **201/201** testes mobile e inventário de contrato atualizado (**10/10**).
- **Typecheck do app limpo**: dois testes pré-existentes (`failureAction`, `qrPairing`) falhavam por estreitamento `never` de `let` atribuído em callback async; corrigidos com caixa mutável, sem enfraquecer asserções.
- **Build Android debug comprovado**: a causa raiz era `node_modules` corrompido (npm ci interrompido) + `JAVA_HOME` em Java 8. Com `npm ci` limpo (647 pacotes) e JDK 17, `assembleDebug` → **BUILD SUCCESSFUL em 25m55s**. APK `com.gasflowdriver` 1.2.2/5, 113.707.558 bytes, SHA-256 `1f9a674d…3d514`. Isso **não** fecha DA-9: release assinado depende de keystore, e o APK debug ainda não foi instalado em aparelho.
- **Lacunas reais expostas (não são regressão)**: o bundle não tem biblioteca de câmera (QR por colar payload; sem permissão `CAMERA`) e não há `POST_NOTIFICATIONS`/FCM. Permanecem bloqueios por hardware/credenciais.
- **Percentuais inalterados (80/10/0 → geral 30,0%)**: DA-4 passou de PENDENTE para PARCIAL (código + testes, sem E2E físico) e DA-9 ganhou evidência de build, mas nenhum marco fecha sem aparelho/keystore/conta Cloudflare. Relatório: `evidence-m2-20-20261114/M2_20_REPORT.md`.

### O que mudou nesta atualização (13/11 — M2.19)

- **Logging global corrigido na origem**: `backend/migrations/env.py` chamava `fileConfig()` (default `disable_existing_loggers=True`) **dentro do processo do app** (boot do Desktop e testes), desativando `gasflow*`/`uvicorn*` e substituindo os handlers do root. Essa era a causa real de `test_seed_does_not_overwrite_a_registered_key` falhar **só na suíte completa** — e um defeito de produção: o app subia mudo, sem o aviso `seed.key_mismatch`. Correção com `attributes["configure_logger"]=False` + `disable_existing_loggers=False`, teste de regressão em `test_desktop_migrations.py` e fixture autouse de isolamento de logging em `conftest.py`.
- **Auto-start do Home Server resolvido e comprovado em boot real**: o WSL2 encerrava a distro quando a última sessão `wsl.exe` terminava, matando o `dockerd` no meio do *restore* e corrompendo o store de redes (`networks have same bridge name`). Agora há tarefa agendada no logon (`deploy/home-server/install-autostart-windows.ps1`) + keep-alive, unidade com `TimeoutStartSec=3600`/`TimeoutStopSec=300`, `Restart=on-failure`, `ExecStop` com `compose stop -t 120` e symlink ASCII `/opt/gasflow`. Três defeitos reais foram corrigidos no caminho: (1) o fallback chamava `compose start` uma única vez e ficava preso em `activating` — agora reaplica `up -d` até `11 running / 0 unhealthy / 0 starting`; (2) o PostgreSQL levava **~25 min** em crash recovery porque o `fsync` arquivo-por-arquivo num HDD de 5400 rpm entrega ~330 kB/s — com `recovery_init_sync_method=syncfs` (PG16) caiu para **30–33 s**; (3) sem `ExecStop` o shutdown não dava checkpoint, forçando a recuperação — agora o Postgres sai com `database system is shut down`. Evidência: boot frio sem intervenção **OK em 851 s** e boot real da máquina em **~4m19s** (`evidence-m2-19-20261113/H_boot_test3.log`).
- **Runtime reconstruído sem perda**: 11/11 containers, **77 tabelas**, `d2_002`, HTTPS 200 + HSTS, **0** portas em `0.0.0.0`, **4 targets `up`**, **52/52** checks de isolamento multi-tenant, **188/188** testes mobile e WebSocket 101 + `connected` + `pong` (token inválido recusado) — tudo salvo em `evidence-m2-19-20261113/`.
- **Backup executado de ponta a ponta**: dump novo com 77 tabelas e SHA-256; timer diário ativo; bundles de `D:\GasFlow-Backups` preservados. Na cópia externa, o script foi corrigido para ancorar na raiz do repositório (gerava bundle incompleto quando chamado de `/root`) e o bundle novo `20261113_141755` passou com manifesto de 28 arquivos.
- **Segurança revalidada no runtime real**: `/metrics` responde **404** na borda e **401** sem credencial direto no backend; backend, postgres, redis, caddy, grafana, prometheus e alertmanager rodam como não-root; caddy com `no-new-privileges`. Ficaram como **WARN** dois problemas de hardening reais: `frontend` (nginx) e `whatsapp` (Node) sobem como root.
- **Suíte completa do backend**: `python -m pytest tests/ -q` → **2759 passed, 30 skipped, 0 failed** em 65:02 (16:xx local). As duas falhas da rodada anterior (M2.17-A.3) eram consequência do `fileConfig()` no boot; com a correção, a suíte fecha verde.
- **Percentuais não mudam (80/10/0 → geral 30,0%)**: HS-8 continua dependendo de reserva DHCP no roteador e teste em 2º dispositivo; HS-10 depende da homologação com o Driver App; Driver App depende de keystore de release e aparelho físico; Cloudflare depende de conta/domínio/token. Nada disso é código faltando.

### O que mudou nesta atualização (13/11 — M2.17-A.3)

- **Suíte completa do backend executada** com o comando oficial do CI (`python -m pytest tests/ -q`, cwd `backend`): **2756 passed, 2 failed, 30 skipped, 2 deselected em 33:00**. As correções da missão anterior (volumes do Home Server e credenciais do laboratório) permanecem aprovadas.
- **Backup off-host fechou o marco 6**: SSD `D:` verificado (NTFS, escrita/leitura com SHA-256), bundle `20261113_084446` com manifesto **26/26 OK** e ACL restritiva, dois bundles antigos preservados sem alteração.
- **Restauração provada**: dump novo restaurado em banco descartável exclusivo com inventário idêntico ao de origem — **77 tabelas, 602 constraints, 339 índices, 51 sequences, `d2_002`** — e banco descartável removido ao final.
- **Infraestrutura revalidada**: Docker Engine 29.9.3 recuperado na distro `GasFlow-HS`, **11/11 containers `healthy`**, HTTPS 200 na borda Caddy com headers de segurança, **4 targets `up`** no Prometheus e Grafana com base `ok`.
- **Falha intermitente do otimizador corrigida na origem**: quando o teto de 1 s expirava antes da primeira solução, a rota era rotulada `provider="fallback"` (que significa "OR-Tools ausente"). Agora há retentativa construtiva sem dependência de relógio; verificado com teto 0 s.
- **Home Server subiu de 70% para 80%** (marco 6). Geral: **30,0%**.

### O que mudou nesta atualização (12/11)

- **M2.16 fechou três frentes no runtime real** (relatório: `docs/m2-campaign/M2_16_CHECKPOINT_REPORT.md`): isolamento multi-tenant **52/52 checks** na API + PostgreSQL reais; backup automatizado com hash, retenção, timer e restauração conferida (77=77 tabelas, 602=602 constraints); observabilidade com **4 targets `up`**, 5 regras de alerta, Grafana provisionado e recuperação após restart em 20s.
- **Home Server subiu de 50% para 70%** (marcos 5 e 9 concluídos).
- **Home Server saiu de 10% para 50%.** A rodada de 11/11 (documentada em `docs/m2-campaign/M2_RUNTIME_VALIDATED.md`) executou de fato o runtime: Docker Engine 29.9.3 na distro WSL2 própria `GasFlow-HS` (nada do host foi tocado), projeto Compose isolado `gasflow-m2-lab`, 6/6 containers `healthy`, PostgreSQL 16 real, migração aplicada até `d2_002` (77 tabelas), login real 200, HTTPS local 200 e backup **restaurado e comparado** em banco descartável.
- **B15/B16 deixaram de bloquear.** O patch do fix gate (mojibake CP850) foi reparado e aplicado em 7/7 arquivos; a migração de merge `d2_002` eliminou o segundo head da Alembic. Evidência de execução: 139 passed na suíte núcleo, 31 passed na suíte QR, 182 passed no mobile.
- **Marcos 2, 3, 4 e 7 do Home Server concluídos** (somados ao marco 1, que já estava). Os marcos 5, 6, 8 e 9 subiram para **PARCIAL** com prova parcial real (não mais "pendente por ausência de execução").
- **Driver App mantido em 10%.** A implementação de QR continua em código com testes verdes (31 backend + 182 mobile), mas segue **não commitada** e **sem E2E físico** — o critério do marco 2 não fecha.
- **Cloudflare permanece 0%** — dependência externa inalterada (conta/domínio/`TUNNEL_TOKEN` ausentes).

### Por que o número ainda é baixo

O que restou no Home Server não é código faltando: é **destino e rede**. Backup off-host depende de uma unidade/compartilhamento externo autorizado; LAN depende de reserva DHCP no roteador e publicação do proxy na interface física. O marco 10 depende de homologação completa. No Driver App, E2E e APK dependem de aparelho Android e toolchain; Cloudflare depende de conta/domínio. Contar isso como concluído inflaria o painel e esconderia exatamente os bloqueios que a campanha precisa expor.

---

## 1. Home Server — 90%

`█████████░` **90%** — 9 de 10 marcos

| # | Marco | Status | Evidência / motivo |
|---:|---|---|---|
| 1 | Auditoria e integração revisadas | ✅ **CONCLUÍDO** | Auditoria M0 completa (10/11 + revalidação 11/11) e consolidação M2 em `docs/m2-campaign/M2_0_INVENTORY_AND_SNAPSHOT.md`: hashes de origem, worktrees mapeadas, B15 diagnosticado (mojibake CP850 à direita), nenhuma worktree original alterada. |
| 2 | Runtime isolado preparado | ✅ **CONCLUÍDO** | Docker Engine **29.9.3** instalado na distro WSL2 própria `GasFlow-HS` (Ubuntu 24.04, kernel 6.18.33.2, x86_64), Compose plugin v5.7.1, `systemd=true`, `docker.service` enabled+active, `docker run --rm hello-world` → `RUN_RC=0`. Docker Desktop **não** foi usado e nenhum container do host foi tocado. |
| 3 | PostgreSQL iniciado e persistente | ✅ **CONCLUÍDO** | `gasflow-hs-lab-postgres` (postgres:16-alpine) `Up (healthy)`, sem porta publicada, volume próprio `gasflow-m2-lab_postgres_data`. Após `docker restart` de postgres + backend: health 200 e **77 tabelas preservadas** — o volume não recriou o cluster. |
| 4 | Migrações reais validadas | ✅ **CONCLUÍDO** | `alembic upgrade head` executado **em PostgreSQL real** no boot do backend (o healthcheck só fica verde depois da migração): `alembic heads/current` → `d2_002`, `alembic_version` no banco → `d2_002`, **77 tabelas**. Fecha B16 (head único via migração de merge). |
| 5 | Integridade e isolamento de dados comprovados | ✅ **CONCLUÍDO** | Probe black-box `backend/scripts/lab_m2_isolation_probe.py` na API real + PostgreSQL real: **52/52 checks PASS**. Dois tenants, IDs locais colidentes (`000001` em ambos) resolvidos pelo tenant da sessão; IDOR em cliente/pedido → 404 e registro alheio intacto; `tenant_id` injetado no payload ignorado; listas de clientes/pedidos/produtos/entregadores/usuários e desativação cross-tenant bloqueadas; logout revoga sessão (401) sem afetar B. Persistência: contagens por tenant idênticas antes/depois de `docker restart` em PostgreSQL + backend, `alembic d2_002`, HTTPS 200. |
| 7 | Restauração comprovada em ambiente descartável | ✅ **CONCLUÍDO** | `pg_restore` em banco descartável `gasflow_restore_test`: OK, 77 tabelas na origem e 77 no restore, `alembic_restore = d2_002`. Restauração executada e comparada, não apenas documentada. |
| 8 | Acesso local HTTPS e fluxos completos | 🔶 **PARCIAL** | HTTPS por LAN validado **sem `curl -k`**: `https://192.168.0.156/` → 200 com `Verify return code: 0` contra a CA interna, TLS 1.3, SAN `192.168.0.156`, HSTS e `Server` removido; API **200/401/401** em `/api/v1/clients/`, `/orders/`, `/products/` e `/auth/me`; WebSocket 101 + `tenant:default` + `pong`. Caddy publica em `192.168.0.156:443` e `127.0.0.1:443`, com **zero** portas em `0.0.0.0`. Continua parcial porque todo o teste partiu do próprio host: **nenhum cliente de outro dispositivo** foi exercitado, e não há regra inbound TCP 443 no Windows Defender nem no firewall Hyper-V (aplicar exige autorização específica). O certificado cobre só o IP de LAN, então loopback não valida por nome. |
| 6 | Backup automatizado validado | ✅ **CONCLUÍDO** | **Off-host fechado em 13/11 (M2.17-A.3)** no SSD `D:` (NTFS, 111 GB, 111 GB livres), com teste de escrita/leitura e SHA-256 conferido. Bundle novo `D:\GasFlow-Backups\20261113_084446`: **28 arquivos**, `MANIFEST.sha256` com **26/26 hashes OK** (reverificados pelo lado Windows), dump `-Fc` de **265.456 bytes**, **77 TABLE DATA**, `OK` com `tables=77`. ACL NTFS restritiva aplicada (só o usuário autorizado, SYSTEM e Administradores; herança removida). **Restauração real provada** em banco descartável exclusivo: **77 tabelas, 602 constraints, 77 PK, 4 FK, 339 índices, 51 sequences, `d2_002`** — inventário idêntico ao de origem (`gasflow_lab`). Os dois bundles antigos foram preservados intactos. |
| 9 | Reinício, recuperação, monitoramento e segurança | ✅ **CONCLUÍDO** | 9/9 containers `healthy` e funcionais (health 200, HTTP 200, HTTPS 200, `PING`→PONG). Prometheus no LAB (`monitoring/prometheus.lab.yml` + exporters): **4 targets `up`** (backend, whatsapp, postgres, node), **5 regras** no grupo `gasflow_alerts`, Alertmanager `healthy`, Grafana `healthy` com datasource e dashboard provisionados. Recuperação: restart de postgres+backend+frontend+caddy → todos `healthy` em **20s**, HTTPS 200, 77 tabelas, `d2_002`. Segurança: `/metrics` **401 sem token**, só o Caddy publica porta (loopback 8443), backend `gasflow`, Grafana `472`, Prometheus `nobody`; resíduo documentado: Caddy/nginx master como root. Nota 13/11 (M2.18): WebSocket **validado no runtime atual**, sem rebuild. O `404` anterior era artefato de sondar `/ws` com `GET` HTTP — `/ws` é rota *WebSocket-only* e não casa com escopo HTTP. Handshake real: token inválido → **403**; token válido → **101** + `type=connected channel=tenant:default` + `ping`→`{"type":"pong"}`, confirmado direto no backend, via nginx, via Caddy e pela porta publicada 8443. |
| 10 | Homologação operacional e documentação | ✅ **CONCLUÍDO** | **Suíte completa VERDE no ext4 em 16/11 (M2.25-D):** `python -m pytest tests/ -q` → **2766 passed, 30 skipped, 0 failed em 699,78 s**, com o código em ext4 e `TMPDIR` em tmpfs. No OneDrive a mesma suíte travava em 30% em estado `D` (9p/drvfs). As duas falhas históricas estão no verde e reconfirmadas isoladas (2 passed): `test_seed_does_not_overwrite_a_registered_key` e o contrato `MobileVersionInfo`/`mobileUpdate.ts`. Somam-se a recuperação após restart (12/12 em 396 s), HTTPS/TLS por LAN com CA interna, WS 101+pong e observabilidade 4/4. Evidência: `evidence-m2-25-26-consolidation-ext4-20261116/logs/`. |

**Concluídos:** 9 · **Parciais:** 1 · **Pendentes:** 0

**Progresso M2:** o Home Server está operacional e agora tem **backup off-host com restauração comprovada**. Em 13/11 o SSD `D:` foi validado (escrita/leitura), um bundle novo foi gerado com manifesto SHA-256 conferido nos dois lados, os dois bundles antigos foram preservados e o dump foi restaurado em banco descartável com inventário idêntico à origem. Restam o acesso por IP de LAN (reserva DHCP no roteador, ação do usuário), o rebuild da imagem do backend para homologar WebSocket e um gate de suíte 100% verde.

---

## 2. Cloudflare Tunnel — 30%

`███░░░░░░░` **30%** — 3 de 10 marcos

| # | Marco | Status | Evidência / motivo |
|---:|---|---|---|
| 1 | Conta, domínio e pré-requisitos confirmados | ⬜ PENDENTE | `cloudflared` 2026.9.1 instalado, mas sem `cert.pem` (`tunnel list` falha); sem domínio registrado; sem `TUNNEL_TOKEN`. Pré-requisitos **ausentes**. |
| 2 | Túnel nomeado criado | ✅ **CONCLUÍDO** | Túnel `gasflow-home-server` (ID `bd9b17d7-fb88-414e-806f-f12f90f2bf29`) existe e conecta: **4 conexões QUIC registradas** nos edges (connIndex 0–3, gig09/gig10/gig11), reconectadas automaticamente no restart da stack em 15/11. Evidência: `evidence-home-server-cloudflare-final-20261115/J_cloudflare_tunnel.log`. |
| 3 | Connector configurado e estável | ✅ **CONCLUÍDO** | `cloudflare/cloudflared:2026.11.0` com **0 restarts**; token por `--token-file` (`/etc/gasflow/tunnel-token`, 440 root:65532, montado read-only em `/run/secrets/`), **nenhum token em env ou Cmd**, **nenhuma porta publicada**; redes `edge` (internal 172.30) + `tunnel_egress` (172.31); autostart pelo passo 4 do `gasflow-start-lab-stack.sh` (valida a forma do token, fail-closed), confirmado no restart controlado de 15/11. |
| 4 | TLS entre túnel e origem validado | ⬜ PENDENTE | `--origin-ca-pool` e "No TLS Verify = OFF" estão no compose; validação real não ocorreu. |
| 5 | DNS e hostnames funcionando | ⬜ PENDENTE | Nenhum hostname definido. |
| 6 | Cloudflare Access no painel administrativo | ⬜ PENDENTE | Depende de conta/domínio. |
| 7 | API externa com autenticação própria | ⬜ PENDENTE | Auth do GasFlow existe; exposição externa nunca testada. |
| 8 | Ausência de exposição pública de serviços internos | ✅ **CONCLUÍDO** | Verificado **com o túnel ativo**, não só no desenho: `docker ps` → **nenhum mapeamento `0.0.0.0`** (Caddy só em `192.168.0.156:443` e `127.0.0.1:443`; postgres e redis com 0 portas publicadas), conector apenas em `edge` (interna) e `tunnel_egress`, **fora** das redes de PostgreSQL e Redis, e **nenhum hostname/DNS publicado** — logo, nenhuma rota de entrada. O preflight reforça os invariantes (16 PASS / 0 FAIL). |
| 9 | Testes externos de painel, API e WebSocket | ⬜ PENDENTE | Nenhum túnel ativo. |
| 10 | Estabilidade, recuperação e documentação externa | 🔶 **PARCIAL** | Estabilidade e recuperação **provadas**: `docker restart` do conector → **4 conexões QUIC re-registradas em 38 s**, connIndex 0–3, 0 fatais, 0 restarts do container; o perfil `tunnel` está no caminho de start (`--profile tunnel`, `cloudflared` listado no `config --services`). Continua parcial porque "documentação externa" depende de marcos que exigem hostname publicado (5, 7 e 9), ainda bloqueados por domínio. |

**Concluídos:** 3 · **Parciais:** 1 · **Pendentes:** 6

> A trilha sobe para 20% com evidência de conector (marcos 2 e 3). Os 8 marcos restantes dependem de **domínio ativo + Cloudflare Access + hostname publicado** — dependência externa, não código. Em 15/11 nada foi comprado, nenhum nameserver foi alterado e nenhum hostname falso foi criado; o painel não pôde ser verificado porque não há navegador interativo neste ambiente.

---

## 3. Driver App — 10%

`█░░░░░░░░░` **10%** — 1 de 10 marcos

| # | Marco | Status | Evidência / motivo |
|---:|---|---|---|
| 1 | Auditoria e arquitetura do aplicativo | ✅ **CONCLUÍDO** | Auditoria M0: identidade, build, ABIs, auth, conexão, fila, permissões, armazenamento, pipeline. |
| 2 | Login e autenticação integrados ao backend | 🔶 **PARCIAL** | QR de vinculação completo em código (backend `/auth/challenge/*`, serviço de desafio e repositório; mobile `PairingScreen`, `QRCodeScanner`, `installationId`, `qrPairing`; desktop perfil/GasFlowClient) e **testado**: 31 passed no backend QR + 182 passed no mobile. Não fecha porque continua **não commitado**, não há E2E físico (Desktop QR → Mobile scan → sessão ativa) e o head não foi homologado por inteiro. |
| 3 | Pedidos e atualização de status | ⬜ PENDENTE | `ASSIGNED→EN_ROUTE→ARRIVED→DELIVERED` implementado e testado em lógica; sem E2E em aparelho. |
| 4 | Disponibilidade e pausa do entregador | 🔶 **PARCIAL** | Implementado em 14/11 (M2.20): `POST /driver/availability` no namespace do app (`require_driver`, escopo por tenant/driver), `setDriverAvailability` + `logic/availability.ts` e toggle na `RouteTodayScreen` lendo o estado de `/driver/me`. Testes: 4 novos no backend (16 passed) e 4 no mobile (201 passed), contrato 10/10. Não fecha o marco porque o critério exige E2E em aparelho físico e `adb devices` está vazio. |
| 5 | GPS e navegação validados | ⬜ PENDENTE | GPS só em primeiro plano (sem background/foreground service); sem navegação turn-by-turn; não validado em aparelho. |
| 6 | Modo offline e sincronização idempotente | ⬜ PENDENTE | Fila persistente com UUID e backoff, testes em Node; não comprovada ponta a ponta com backend real. |
| 7 | Comprovante de entrega | ⬜ PENDENTE | Apenas `proof_type: MANUAL_CONFIRMATION`; sem foto/assinatura no app. |
| 8 | Notificações e comunicação | ⬜ PENDENTE | Comunicação HTTP/WS existe; **sem push/FCM** e sem permissão `POST_NOTIFICATIONS`. |
| 9 | APK assinado, compatível e atualização validada | 🔶 **PARCIAL** | 14/11 (M2.20): `assembleDebug` executado de ponta a ponta → **BUILD SUCCESSFUL** em 25m55s (causa raiz: `node_modules` corrompido + `JAVA_HOME` em Java 8). APK debug `com.gasflowdriver` 1.2.2/5, 113.707.558 bytes, SHA-256 `1f9a674d…3d514`. Continua parcial: release assinado exige `keystore.properties` (ausente) e nenhuma instalação/atualização foi validada em aparelho. |
| 10 | Testes físicos completos e homologação | ⬜ PENDENTE | Nenhum teste em aparelho físico nesta máquina (sem adb/dispositivo). |

**Concluídos:** 1 · **Parciais:** 1 · **Pendentes:** 8

> A implementação do marco 2 está inteira em código e agora tem evidência de teste (backend + mobile). O que falta é o que a campanha não consegue produzir sozinha: **commit/homologação do head** e **aparelho físico** para o E2E.

---

## 4. Cálculo do progresso geral

```
Home Server        = 9/10 × 100 = 90,0%
Cloudflare Tunnel  = 3/10 × 100 = 30,0%
Driver App         = 1/10 × 100 = 10,0%

Geral = (90,0 + 30,0 + 10,0) / 3 = 43,3%
```

Representação: `████▎░░░░░` (1 segmento = 10 p.p.).

**Marcos concluídos no total:** 13 de 30.
**Marcos parciais:** 5 (Home Server 8; Cloudflare 10; Driver App 2, 4 e 9).
**Marcos pendentes:** 12 de 30.

---

## 5. Bloqueios que impedem avanço

| Bloqueio | Trilha afetada | Marco(s) travado(s) |
|---|---|---|
| **RESOLVIDO 11/11** — Fix gate (patch CP850 reparado, 7/7 aplicados; 139 passed no recorte núcleo) | Home Server | — |
| **RESOLVIDO 11/11** — Alembic com 2 heads (merge `d2_002`, `upgrade head` verde em PostgreSQL real) | Home Server | — |
| **RESOLVIDO 13/11** — Backup off-host no SSD `D:` com manifesto SHA-256, ACL restritiva e restauração provada em banco descartável | Home Server | — |
| Suíte completa segue com 2 falhas: contrato `MobileVersionInfo`/`mobileUpdate.ts` (Driver App) e captura de `caplog` do teste de seed, que só falha em execução completa (causa não identificada; `init_db` emite o aviso corretamente) | Driver App / Home Server | 8, 10 |
| Suíte completa tem 2 falhas conhecidas: contrato `MobileVersionInfo`/`mobileUpdate.ts` (Driver App) e `test_seed_does_not_overwrite_a_registered_key` (captura de log dependente de ordem) | Home Server (transversal) / Driver App | 10 |
| **MITIGADO 16/11 (M2.27)** — `GASFLOW_LAN_IP` divergente do IP real derrubava o Caddy (`cannot assign requested address`). O autostart agora reconcilia o IP sozinho. **Segue em aberto** a reserva de DHCP no roteador (sem reserva, o IP muda com a rede) e a regra inbound 443, que exige autorização | Home Server | 8 |
| Homologação do head `d2_002` incompleta (suíte completa + gate) | Home Server (transversal) | 10 |
| **RESOLVIDO 12/11** — Isolamento multi-tenant re-provado na API + PostgreSQL reais (52/52 checks, persistência após restart) | Home Server | — |
| **RESOLVIDO 12/11** — Monitoramento executado no LAB (4 targets up, 5 regras, Grafana healthy) e recuperação validada em 20s | Home Server | — |
| **PARCIALMENTE RESOLVIDO 15/11** — túnel e token já existem e conectam (4 QUIC, autostart); falta **domínio ativo, Access e hostname publicado** | Cloudflare | 1, 4–10 |
| Trabalho D2 ainda **não commitado** na branch da campanha | Driver App / integração | 2 |
| Sem aparelho físico / adb | Driver App | 2, 3, 5, 6, 9, 10 |
| APK universal com `librnscreens` só arm64; toolchain Android ausente nesta máquina | Driver App | 9, 10 |
| Disponibilidade/pausa não implementada | Driver App | 4 |
| Comprovante só manual | Driver App | 7 |
| Sem push/FCM | Driver App | 8 |

---

## 6. Histórico de atualizações

| Data | Evento | Home | Cloudflare | App | Geral |
|---|---|---:|---:|---:|---:|
| 10/11/2026 | Linha de base M0 (auditoria) — *valor do App era inconsistente no arquivo: painel 10% × tabela 20%* | 10% | 0% | 20%* | 10,0%* |
| 11/11/2026 | Revalidação M0: marco 2 do App rebaixado para PARCIAL (D2 não commitado, 2 heads, testes da área falhando); regressões B15/B16 registradas; IP .152→.156 | 10% | 0% | **10%** | **6,7%** |
| 11/11/2026 | Campanha M2: B15 reparado e aplicado, B16 fechado (`d2_002`), runtime LAB executado (Docker/WSL, 6/6 healthy, PostgreSQL real, HTTPS 200, backup+restore 77/77) | **50%** | 0% | 10% | **20,0%** |
| 12/11/2026 | Fechamento documental da campanha M2: painel alinhado às evidências de `docs/m2-campaign/M2_RUNTIME_VALIDATED.md` | 50% | 0% | 10% | **20,0%** |
| 12/11/2026 | M2.16 Checkpoints A/B/C: isolamento multi-tenant 52/52 + persistência (marco 5), backup com hash/retenção/timer/restore (marco 6 ainda sem off-host), observabilidade e recuperação (marco 9) | **70%** | 0% | 10% | **26,7%** |
| 13/11/2026 | M2.17-A.3: suíte completa (2756 passed / 2 failed / 30 skipped, 33:00), SSD `D:` validado, bundle novo com manifesto 26/26 e restauração em banco descartável idêntica à origem (77/602/339/51/`d2_002`) — **marco 6 concluído** | **80%** | 0% | 10% | **30,0%** |
| 15/11/2026 | M2.24: `.env.lab` destruído reconstruído a partir dos containers (61 valores, 0 divergências), stack recuperada, Mirrored comprovado por MAC/gateway/métrica, Caddy em `192.168.0.156:443` com TLS validado e WS 101 (21/21), restart controlado 12/13 em 5m54s, backup de 15/11 ok (sem off-host: SSD `D:` ausente), 2 falhas históricas verdes; **suíte completa travou em I/O (30%)** — marcos Cloudflare 2 e 3 concluídos | **80%** | **20%** | 10% | **36,7%** |
| 16/11/2026 | M2.27: runtime migrado para ext4 (`/opt/gasflow` → `/srv/gasflow-native`, `.env.lab` com hash igual, 0 caminhos `/mnt/c` no compose); incidente de troca de rede do host diagnosticado e corrigido (certificado reemitido, HTTPS 200 com `ssl_verify_result=0`); guarda de IP no autostart; restart 12/12 em 268 s; backup 273.896 B e **restore isolado 12/12**; doc `docs/operations/HOME_SERVER_CLOUDFLARE_FINAL.md`; 2 commits locais. Percentuais mantidos por falta de marco novo | 90% | 30% | 10% | **43,3%** |
| 16/11/2026 | M2.25–M2.26: consolidado o que eram 1.878 entradas de status (1.253 só CRLF, 518 geradas), cópia de desenvolvimento migrada para ext4 em `/srv/gasflow-native` com equivalência medida (1.358 iguais / 1 divergente explicado / 1 excluído), **suíte completa verde 2766 passed em 11m39s**, 12 commits temáticos locais, HTTPS por LAN com CA interna 21 PASS, WS 101+pong, restart 12/12 em 396 s, túnel reconectando 4 QUIC em 38 s e preflight 16 PASS; **marco HS-10 e CF-8 concluídos** | **90%** | **30%** | 10% | **43,3%** |

> *A inconsistência de 10/11 (painel publicado em 10% × tabela marcando 2 concluídos/20%) foi **resolvida em 11/11 rebaixando o marco 2** — o critério do marco não era atendido. Por isso o App cai de 20% (tabela) para 10% e o Geral de 10,0% para 6,7%.

> **Regra para as próximas fases:** ao concluir uma fase, atualizar este arquivo, recalcular as quatro porcentagens, registrar a evidência do marco e mostrar as barras no relatório final **e** na resposta ao usuário. Não contabilizar código sem teste, teste simulado onde o critério exige runtime real, build sem instalação validada, configuração sem teste funcional ou funcionalidade com falha bloqueadora.
