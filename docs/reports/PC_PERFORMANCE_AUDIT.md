# GasFlow — Auditoria de Desempenho do PC e Organização do Ambiente

**Data:** 2026-12-06
**Autor:** IA1 (missão de recuperação de desempenho — diagnóstico somente leitura)
**Escopo:** Windows + WSL2 + Docker + pastas de desenvolvimento do GasFlow
**Princípio:** nada foi apagado, movido, desinstalado, reiniciado ou limpo. Só foram encerrados processos **iniciados por mim** nesta missão.

---

## 0. Resumo em uma página

| Achado | Impacto |
|---|---|
| **1 build Android de outra sessão (IA2)** ocupava 100% da CPU (4 threads) e ~1,5 GB de RAM | Era a causa dominante da lentidão no momento da medição |
| **Commit charge de 14–16 GB** contra 11,8 GB de RAM + 8 GB de pagefile | Paginação constante para **HDD de 5400 rpm** → travamentos |
| **13 containers Docker** ativos — `gasflow-e2e-backend` a **460% de CPU** e `twenty-server-1` a **290%**, sozinhos saturando os 4 threads | Causa da CPU em 94% mesmo após os builds pararem |
| **~12 GB recuperáveis no Docker** (8,44 GB build cache + 1,70 GB volumes + 1,84 GB imagens) | Desperdício de disco, sem risco se revisado |
| **Disco virtual do Home Server (21,3 GiB) dentro do OneDrive**, em pasta chamada literalmente `%TEMP%` | Risco de corrupção + sincronização de 21 GB; **NÃO é lixo** |
| **Defender sem nenhuma exclusão** | Cada `node_modules`/build é escaneado em tempo real |
| **11 worktrees Git** + 3 pastas de Desktop com o mesmo nome em codificações diferentes | Duplicação e confusão; espaço e I/O |
| **631 GB livres de 930 GB (67,9%)** | Espaço **não** é o problema |
| **SSD externo não está conectado** (só 1 disco físico) | A premissa do briefing não vale hoje |

---

## 1. Hardware verificado

| Item | Valor medido |
|---|---|
| CPU | Intel Core i3-10110U @ 2,10 GHz — **2 núcleos / 4 threads** |
| RAM | **11,82 GB** |
| Disco | **TOSHIBA MQ04ABF100** — HDD, 931,5 GB, `HealthStatus = Healthy`, `MediaType = HDD` |
| Discos físicos | **apenas 1** — o SSD externo citado no briefing **não está conectado** |
| `C:` | 930,3 GB totais, **631,3 GB livres (67,9%)** |
| Plano de energia | **Equilibrado** |
| Alimentação | Na tomada, bateria 100% |
| Pagefile | `C:\pagefile.sys` — 8.192 MB alocados, 2.242 MB em uso |
| Commit | limite 19,8 GB; **usado 14,3–16,3 GB** |
| Boot | 06/12/2026 07:24 |

**Conclusão:** o hardware é modesto (2 núcleos, HDD), mas o gargalo imediato não é espaço em disco. É **pressão de memória + CPU saturada + I/O em HDD**.

---

## 2. Estado inicial de CPU, RAM e disco

Medição feita no início da missão, com o ambiente como estava:

| Métrica | Valor |
|---|---|
| CPU | **100%** (pico) — depois caiu para 38–46% quando o build alheio terminou |
| RAM livre | 2,59 GB → 3,09 GB |
| RAM usada | 73,9% |
| Commit usado | 9,23 GB (início) → 16,3 GB (durante minha varredura) |

**Top consumidores de RAM no pico:**

| Processo | RAM | Observação |
|---|---|---|
| `java` (PID 13952/12520) | 1,3–1,5 GB | **Build Gradle de outra sessão** em `C:\gflow-ota-20261206` |
| `vmmemWSL` | 0,8–1,1 GB | Memória do WSL2/Docker |
| `Code` (2 processos) | 0,54 + 0,55 GB | VS Code |
| `brave` | 0,37 GB | Navegador |
| `opencode` (2) | 0,26 + 0,19 GB | Este agente + serviço |
| `MsMpEng` | 0,20 GB | Defender |
| `OneDrive.Sync.Service` | 0,18 GB | Sincronização |
| `com.docker.backend` | 0,18 GB | Docker |

**CPU por processo (janela de 4 s, no pico):** `java` ≈ 13,4 s de CPU em 4 s (≈ 335% de um núcleo, saturando os 4 threads). Todo o resto era < 2,5 s.

---

## 3. Processos, serviços e concorrência

### 3.1 Builds e agentes concorrentes

- Havia **dois** ambientes de build ativos ao mesmo tempo: o meu (`C:\gflow-ota\r1`) e **outro de outra sessão** (`C:\gflow-ota-20261206`).
- O build alheio era `gradlew assembleRelease --no-daemon`, iniciado 11:34, dentro do mesmo processo OpenCode (pty `7ff29afa…`), com um shell novo criado às 11:44 que **não fui eu**. Confirma a presença da **IA2** na mesma máquina.
- **Não encerrei** nada da IA2. Encerrei apenas o **meu** build (PID 1676 + árvore) e a **minha** varredura travada.

### 3.2 Docker

- **13 containers em execução**. `docker stats --no-stream` (resposta final, após ~4 min de espera) — números **exatos**:

| Container | CPU | Memória |
|---|---|---|
| **`gasflow-e2e-backend`** | **459,76 %** | 139,2 MiB |
| **`twenty-server-1`** | **289,97 %** | 900,1 MiB |
| `gasflow-hs-lab-backend` | 12,42 % | 131,8 MiB |
| `gasflow-hs-lab-postgres` | 9,22 % | 29,73 MiB |
| `gasflow-e2e-redis` | 1,54 % | 7,47 MiB |
| `twenty-redis-1` | 1,09 % | 30,54 MiB |
| `gasflow-hs-lab-redis` | 0,96 % | 6,32 MiB |
| `gasflow-hs-lab-whatsapp` | 0,35 % | 105,6 MiB |
| `gasflow-hs-lab-caddy` | 0,16 % | 20,31 MiB |
| `twenty-db-1` | 0,08 % | 34,64 MiB |
| `gasflow-e2e-postgres` | 0,01 % | 44,96 MiB |
| `gasflow-hs-lab-frontend` | 0,00 % | 6,63 MiB |
| `gasflow-e2e-frontend` | 0,00 % | 7,35 MiB |

> **Leitura crítica:** `gasflow-e2e-backend` (460 %) + `twenty-server-1` (290 %) = **~750 % de CPU** num processador de **4 threads**. Ou seja, só esses dois containers já pedem ~7,5 núcleos — o dobro do que a máquina tem. É a razão direta de `vmmemWSL` aparecer com ~146 % de CPU e 3,3 GB de RAM depois que meus builds pararam.

- `docker system df` — **exato**:

| Tipo | Total | Ativos | Tamanho | Recuperável |
|---|---|---|---|---|
| Images | 25 | 10 | 7,162 GB | **1,84 GB (25 %)** |
| Containers | 16 | 13 | 11,08 MB | 1,503 MB (13 %) |
| Local Volumes | 38 | 18 | 2,29 GB | **1,697 GB (74 %)** |
| Build Cache | 281 | 0 | **13,01 GB** | **8,441 GB** |

- **Total potencialmente recuperável no Docker: ~12 GB** (8,44 + 1,70 + 1,84), sem contar os containers.
- Disco do Docker: `docker_data.vhdx` = **23,5 GB**; `main\ext4.vhdx` = 0,1 GB.
- Limite de memória do Docker Desktop: 5,788 GiB.

### 3.3 WSL2

| Distro | Estado | Disco |
|---|---|---|
| `Ubuntu-24.04` | Stopped | `ext4.vhdx` = **9,77 GB** |
| `docker-desktop` | Running | `docker_data.vhdx` = 23,5 GB |
| `GasFlow-HS` | Stopped | **21,3 GiB dentro do OneDrive** (ver §4.2) |

### 3.4 Tarefas agendadas do GasFlow

| Tarefa | Estado |
|---|---|
| GasFlow Home Server | Ready |
| GasFlow Home Server Health | **Running** |
| GasFlow Backup Internal | Ready |
| GasFlow Backup Internal Watchdog | Ready |
| GasFlow Backup SSD | **Disabled** |
| GasFlow Backup SSD Watchdog | **Disabled** |
| GasFlow Boot Evidence Collector | Ready |

### 3.5 Inicialização automática e indexação

- `Run` do usuário: **OneDrive**, `Microsoft.Lists` (OneDrive Sync Service), **Docker Desktop**, Edge autolaunch.
- **Windows Search (`WSearch`) = Running / Automatic** — indexa o OneDrive (que contém o repositório e o VHDX).
- **Defender:** `RealTimeProtectionEnabled = True`, `BehaviorMonitorEnabled = True`, **`ExclusionPath` vazio**.

---

## 4. Inventário de pastas do GasFlow

### 4.1 As três pastas "automação zap" no Desktop

Os três nomes parecem iguais na tela, mas têm **codificações diferentes**:

| Pasta (bytes do nome) | Conteúdo | Classificação |
|---|---|---|
| `automação zap` — `97,117,116,111,109,97,195,167,195,163,111,32,122,97,112` (correto, U+00E7/U+00E3) | **Raiz do projeto**: repositório `GasFlow` + 11 worktrees + `%TEMP%` + `evidence-*` | **A — principal ativa** |
| `automaÃ§Ã£o zap` — `97,117,116,111,109,97,195,131,194,167,…` (mojibake) | apenas uma cópia `GasFlow-f8` | **C — clone redundante (a confirmar)** |
| `automa<U+F02A>` — `97,117,116,111,109,97,61482` (caractere privado) | cópia `GasFlow` + `pytest-consolidated.log` | **E — desconhecida, verificar antes** |

### 4.2 O `%TEMP%` dentro do projeto — **NÃO É LIXO**

```
C:\Users\mathe\OneDrive\Desktop\automação zap\%TEMP%\opencode\gasflow-m2-2\GasFlow-HS-rootfs\ext4.vhdx
```

- **É o disco da distro WSL `GasFlow-HS`** (o Home Server). Confirmado no registro:
  `HKCU\...\Lxss\GasFlow-HS\BasePath = ...\automação zap\%TEMP%\opencode\gasflow-m2-2\GasFlow-HS-rootfs`
- Tamanho: **22.873.890.049 bytes = 21,3 GiB**, 10 arquivos.
- Última escrita: **06/12/2026 07:35** (quando o Home Server subiu).
- Atributo `Archive` (totalmente local, não é placeholder de nuvem).
- **Risco grave:** é um disco virtual **ativo** dentro do OneDrive, em caminho com nome de temporário. Qualquer "limpeza de %TEMP%" ou sincronização falha pode **destruir o Home Server**.
- **Ação:** preservar; recomendar mover para caminho local estável (ex.: `C:\GasFlow-HS\`) com a distro parada.

### 4.3 Worktrees Git (11)

`git worktree list` → 11 worktrees, todos sob o projeto principal:

| Worktree | Branch | HEAD | Dirty | mobile/node_modules | android/build | Tamanho |
|---|---|---|---|---|---|---|
| GasFlow | `main` | `3a95444` | **2** | sim | sim | não medido (>45 s) |
| GasFlow-ai-final | `feat/ai-final-homolog` | `2c3e2f8` | 0 | sim | sim | não medido |
| GasFlow-cve-fix | `fix/security-body-parser-cve` | `3247952` | 0 | não | não | não medido |
| GasFlow-d2-qr-implementation | `GasFlow-d2-qr-implementation` | `599e2d3` | 0 | não | não | **27,7 MiB** |
| GasFlow-f8 | `feat/f8-home-server-ui` | `51892e9` | 0 | não | não | não medido |
| GasFlow-freebuff | `parallel/freebuff-mobile-p0` | `92e3d50` | 0 | não | não | **30,3 MiB** |
| GasFlow-integration | `feature/d2-qr-device-binding-v2` | `b4205a4` | 0 | sim | sim | não medido |
| GasFlow-m2-global | `campaign/m2-global-50pct` | `96232d8` | 0 | sim | sim | não medido |
| GasFlow-opencode | `parallel/opencode-data` | `d256ac6` | 0 | não | não | **35,7 MiB** |
| GasFlow-pro-main | `feat/driver-pro-main` | `c717ae2` | 0 | sim | sim | não medido |
| GasFlow-pro-redesign | `feat/driver-pro-redesign` | `19608e7` | 0 | sim | sim | não medido |

> Todos os worktrees estão **limpos**, exceto o principal (2 entradas: `M mobile/package.json` só line-ending e `?? mobile/release-notes/1.2.3.md`). Nenhum worktree contém trabalho não commitado — mas **isso não autoriza removê-los**: branches podem conter commits exclusivos ainda não mesclados.

**`git worktree list` também marca `GasFlow-ai-final` como `locked`.**

### 4.4 Outras pastas do projeto (medidas)

| Pasta | Tamanho | Observação |
|---|---|---|
| `%TEMP%` | **21,3 GiB** | Disco do Home Server (preservar) |
| `evidence-m2-21-20261114` | 162,4 MiB | Evidência antiga |
| `GasFlow-opencode` | 35,7 MiB | Worktree |
| `GasFlow-freebuff` | 30,3 MiB | Worktree |
| `GasFlow-d2-qr-implementation` | 27,7 MiB | Worktree |
| `GasFlow-backups` | 4,45 MiB | 731 arquivos |
| `evidence-*` (≈45 pastas) | ~0,4 GiB somados | Evidências de 2026-11 |
| `docs` | 17,7 KiB | 1 relatório |
| `.tmp-mission` | 326 KiB | temporário |
| `.gasflow-finalization-backup` | 69 KiB | backup |

### 4.5 Fora do OneDrive (`C:\`)

> **Como ler esta tabela:** `não medido (>45 s)` = a enumeração excedeu 45 s e foi **abortada de propósito** para não competir com a IA2 nem martelar o HDD. Não significa pasta vazia.

| Caminho | Tamanho | Classificação |
|---|---|---|
| `C:\gasflow-ascii` | não medido (>45 s) | cópia antiga do projeto — **avaliar** |
| `C:\GasFlow-Backup-Staging` | não medido (>45 s) | backup — **preservar até revisar** |
| `C:\GasFlow-Preservacao` | ~0 (8 arquivos) | marcador de preservação |
| `C:\GasFlowBackups` | ~0 (16 arquivos) | backup pequeno |
| `C:\gflow` | não medido (>45 s); `mobile\node_modules` = 220 MiB | workspace de build da 1.2.2 (histórico meu) |
| `C:\gflow-ota` | não medido; componentes: `r1\mobile\node_modules` = 220 MiB, `venv` = 305 MiB | workspace de build desta missão |
| `C:\gflow-ota-20261206` | não medido (>45 s) | workspace de build de **outra sessão (IA2)** — não tocar |
| `C:\gf` | não medido (>45 s) | **desconhecido — verificar antes de qualquer ação** |
| `C:\gfd` | não medido (>45 s) | **desconhecido — verificar antes de qualquer ação** |
| `C:\c` | 30 MiB | desconhecido |
| `C:\temp` | 100 MiB | temporário |
| `C:\Users\mathe\.gradle\caches` | não medido (cache grande) | cache Gradle — **regenerável** |
| `C:\Users\mathe\.gradle\wrapper` | não medido | wrapper Gradle |
| `C:\Users\mathe\AppData\Local\npm-cache` | não medido | cache npm — **regenerável** |
| `C:\Users\mathe\AppData\Local\Docker` | **23,62 GiB** (74 arquivos) | VHDX do Docker |
| `C:\Users\mathe\AppData\Local\Temp\opencode` | 10 MiB (106 arquivos) | temporários de agentes |
| `C:\Android` | não medido (>45 s) | SDK Android (build-tools 35.0.0 em uso) |

### 4.6 Outros projetos no Desktop (não-GasFlow)

| Pasta | Conteúdo | Classificação |
|---|---|---|
| `entregadorGasFlow` | **repositório Git próprio** (`.git`, `node_modules`, `dist`, `src`) | **E — projeto independente; não tocar** |
| `GasFlow-CA` | certificado raiz (631 bytes) | preservar |
| `GasFlow-HS-rootfs` | **vazia** | — |
| `experimento`, `dio-projects`, `aprendendo python` | outros projetos | não tocar |

---

## 5. Diretórios grandes e finalidade

| Item | Tamanho | Finalidade | Redundante? |
|---|---|---|---|
| `%TEMP%\...\ext4.vhdx` | 21,3 GiB | **Disco do Home Server** | **NÃO — crítico** |
| `docker_data.vhdx` | 23,5 GiB | Imagens/volumes Docker | Sim — **~12 GB recuperáveis** (build cache 8,44 + volumes 1,70 + imagens 1,84) |
| Build cache do Docker | **13,01 GB** (0 ativos) | Camadas de build acumuladas | **Sim — 8,44 GB seguros de remover** |
| `Ubuntu-24.04\ext4.vhdx` | 9,77 GiB | Distro WSL de uso geral | Não |
| `C:\gflow`, `C:\gflow-ota`, `C:\gflow-ota-20261206` | ver §4.5 | Workspaces de build Android | Sim, após confirmar |
| `C:\gasflow-ascii`, `GasFlowBackups`, `GasFlow-Backup-Staging`, `GasFlow-Preservacao` | ver §4.5 | Cópias/backups | A avaliar |
| Worktrees com `node_modules` + `android/build` (6) | estimado 0,5–2 GiB cada | Builds paralelos | Sim, se branches já mescladas |

> **Limitação declarada:** 7 worktrees não puderam ser medidos — a varredura completa estoura 45 s cada e a missão proíbe I/O pesado concorrente com a IA2. Os valores acima são exatos para o que foi medido e **estimados** apenas onde indicado.

---

## 6. Arquivos temporários identificados

| Caminho | Tamanho | Situação |
|---|---|---|
| `…\automação zap\%TEMP%` | 21,3 GiB | **NÃO é temporário** — disco do Home Server |
| `…\automação zap\.tmp-mission` | 326 KiB | temporário de agente |
| `…\automação zap\.gasflow-finalization-backup` | 69 KiB | backup pequeno |
| `…\automação zap\.ollama-disable-backup-20261203` | 2 KiB | backup de config |
| `…\automação zap\.ruff_cache` | 78 B | cache de lint |
| `C:\Users\mathe\AppData\Local\Temp\opencode\pc-audit` | ~1 MB | **criado por mim nesta missão** (scripts/logs) |

---

## 7. Ações seguras realizadas

1. **Encerrei o meu próprio build Gradle** (PID 1676 e árvore), que saturava a CPU — alinhado a "deixar o PC mais leve".
2. **Encerrei a minha própria varredura travada** (PID 12384), que estava presa no OneDrive.
3. **Nenhuma** exclusão, movimentação, desinstalação, `git clean`, `git reset`, `worktree prune`, `docker prune`, reinício de WSL/Docker/Home Server.
4. **Nenhum** processo da IA2, do Home Server ou de aplicações do usuário foi encerrado.
5. Criei apenas scripts/logs em `%LOCALAPPDATA%\Temp\opencode\pc-audit` e **um** relatório em `docs/reports/` (untracked, sem commit).

---

## 8. O que ainda precisa de autorização

| Ação | Ganho estimado | Risco | Precisa de |
|---|---|---|---|
| Parar stacks Docker ociosas (`gasflow-e2e-*`, `twenty-*`) | **libera ~750 % de CPU** (e2e-backend 460 % + twenty-server 290 %) + ~1,1 GB RAM | baixo | autorização |
| `docker builder prune` (build cache) | **8,44 GB disco** (13,01 GB total, 0 ativos) | baixo | autorização |
| `docker volume prune` (volumes órfãos) | **1,70 GB disco** | baixo-médio (revisar volumes antes) | autorização |
| `docker image prune` | **1,84 GB disco** | baixo | autorização |
| Mover o VHDX do Home Server para `C:\GasFlow-HS` (distro parada) | tira 21,3 GB do OneDrive; protege o HS | médio (exige `wsl --export/--import`) | autorização + janela |
| Excluir OneDrive sync do repositório (mover dev para `C:\dev`) | reduz I/O, indexing, sync e latência de Git | médio | autorização |
| Adicionar exclusões no Defender (`node_modules`, `.gradle`, Android SDK, builds) | builds muito mais rápidos | baixo | autorização |
| Desativar indexação do WSearch em OneDrive/dev | menos I/O de fundo | baixo | autorização |
| Remover worktrees antigos (após revisar branches) | vários GB | médio | autorização |
| Remover cópias `mojibake`, `PUA`, `gasflow-ascii`, backups antigos | GB | médio | autorização + verificação |

> **Resumo do potencial:** ~**12 GB de disco** no Docker + ~**750 % de CPU** liberados ao parar 2 containers + **21,3 GB** fora do OneDrive. Nada disso foi executado.

---

## 9. Recomendações para manter o PC leve

**Ordem de impacto:**

1. **Tirar o desenvolvimento do OneDrive.** É a causa estrutural: sincronização + placeholders + indexação + antivírus sobre `node_modules`. Um repositório em `C:\dev\GasFlow` elimina boa parte do I/O de fundo.
2. **Tirar o VHDX do Home Server do OneDrive e do `%TEMP%`.** Além do risco de perda, são 21,3 GB sendo sincronizados/indexados.
3. **Um build por vez.** Dois `assembleRelease` simultâneos em 2 núcleos + HDD não cabem. Serializar agentes/builds.
4. **Docker sob demanda — prioridade máxima imediata.** `gasflow-e2e-backend` (460 %) + `twenty-server-1` (290 %) consomem ~750 % de CPU num CPU de 4 threads. Subir `gasflow-e2e`/`twenty` só quando necessário; `docker compose down` ao terminar. Rodar `docker builder prune` libera 8,44 GB.
5. **Exclusões no Defender** para `node_modules`, `.gradle`, `C:\Android`, `build`, `.cxx`.
6. **Desligar indexação** do Windows Search nas pastas de código.
7. **Consolidar worktrees.** 11 worktrees para um projeto só geram confusão e `node_modules` duplicados; manter os ativos e arquivar os demais (com tag/branch preservada).
8. **Memória:** com 11,8 GB e commit de 16 GB, evitar VS Code + 2 builds + 13 containers ao mesmo tempo. Fechar o que não estiver em uso.
9. **Considerar SSD interno/externo** para builds: o HDD é o teto de desempenho desta máquina.

---

## 10. Comparação antes/depois das ações seguras

| Métrica | Antes (com meu build + build da IA2) | Depois (meus builds/varreduras encerrados) |
|---|---|---|
| CPU | **100%** | 38–46% no intervalo; depois **94%** puxado por `vmmemWSL` |
| RAM livre | 2,59 GB | 4,04 GB (pico) → 1,79 GB com Docker/WSL ativo |
| Processos `java` | 3 (incluindo 1,5 GB) | 0 |
| Maior consumidor | build Gradle alheio (1,5 GB, 100% CPU) | **`vmmemWSL` 3,3 GB e ~146% de CPU** |
| Espaço em disco | 631,6 GB livres | 631,3 GB livres (variação normal) |

**Observação importante:** quando meus builds pararam, o gargalo **não desapareceu** — migrou para o Docker/WSL. `docker stats` demorou ~4 min para responder, e quando respondeu mostrou `gasflow-e2e-backend` a **459,76 %** e `twenty-server-1` a **289,97 %** de CPU — ~750 % num CPU de 4 threads. Ou seja: **parar essas duas stacks é a ação de maior impacto imediato**, mas só com autorização.

> A queda de RAM livre para 1,79 GB no fim deve-se ao Docker/WSL e ao cache de arquivos das minhas varreduras (reclaimável), não a um novo consumo permanente meu.

---

## 11. Limitações desta auditoria

- **SSD externo ausente**: só há 1 disco físico (HDD). A configuração do briefing não se confirma hoje.
- **7 worktrees não medidos** em bytes: a varredura excede 45 s cada e a missão proíbe I/O pesado concorrente com a IA2. Não inventei valores; marquei como "não medido".
- **SMART detalhado** não foi lido (apenas `HealthStatus = Healthy`).
- **Contagem de uso de CPU/RAM** é uma fotografia de instantes, não uma média histórica.
- Não avaliei o conteúdo interno de `entregadorGasFlow` (projeto independente) nem das cópias mojibake/PUA além do primeiro nível.
