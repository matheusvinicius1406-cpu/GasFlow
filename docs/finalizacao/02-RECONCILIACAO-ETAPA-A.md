# 02 — Reconciliação da árvore de produção com a árvore versionada (Etapa A)

**Data:** 30/11/2026
**Classificação da etapa:** **CONCLUÍDA** (reconciliação) · **PARCIAL** (gate de build/runtime)
**Nenhum commit, push ou alteração em `/srv/gasflow-native` foi realizado.**

## 1. Ponto de partida real

| Árvore | Branch | HEAD | Estado |
|---|---|---|---|
| `GasFlow-f8` (Windows, árvore de trabalho canônica) | `feat/f8-home-server-ui` | `0c69834` | limpa antes desta etapa, exceto `.gitignore` e diretórios não rastreados já existentes |
| `/srv/gasflow-native` (produção/lab) | `release/monorepo-home-server-cloudflare` | `6f565b4` | 11 arquivos modificados + 11 não rastreados |

Os históricos continuam sem ancestralidade comum. A reconciliação foi feita por **conteúdo**, não por merge de histórico: para cada arquivo, o conteúdo de `/srv` em `HEAD` foi comparado com o conteúdo de `main`. Nos 10 arquivos em que a base era idêntica (ignorando CRLF), a alteração não commitada de produção foi aplicada diretamente. O único arquivo com divergência real de base foi `deploy/home-server/backup-lab.sh`, resolvido por merge 3-way manual.

## 2. O que produção tinha e a árvore versionada não tinha

### 2.1 Código e testes (portados)

| Arquivo | Conteúdo trazido | Verificação |
|---|---|---|
| `backend/app/presentation/api/core/server_overview.py` | endpoint `GET /admin/server/overview` (635 linhas), somente leitura, com escopo WSL2 explícito | 12 testes |
| `backend/tests/test_server_overview.py` | cobertura de autorização, dados parciais, falha de fontes, sanitização e ausência de escrita | 12 testes |
| `backend/app/main.py` | import, `include_router` e inclusão na lista de routers do SPA fallback | testes de overview e Nginx |
| `backend/constraints.txt` | 49 versões exatas extraídas da imagem em execução | build do backend |
| `backend/Dockerfile` | base fixada por digest, sem `apt-get upgrade`, sem `gcc`, `COPY --chown`, `pip -c constraints.txt` | build do backend |
| `backend/tests/conftest.py` | ambiente hermético: remove chaves operacionais herdadas, força backends `memory`, usa `/dev/shm` e recusa engine que não seja o SQLite isolado | suíte focada |
| `backend/tests/test_nginx_routing.py` | asserts do resolver dinâmico do upstream | 70 testes |
| `frontend/nginx.conf` | `resolver 127.0.0.11` + variável de upstream para re-resolução após recriar o backend | teste de rotas + `compose config` |
| `frontend/src/features/driver/__tests__/DriverGpsGate.test.tsx` | `waitFor` no selo "Ativo" (remove flake, não enfraquece a asserção) | **não executado** (sem `node_modules` no Windows) |
| `deploy/home-server/.env.lab.example` | `POSTGRES_RUNTIME_USER/PASSWORD`, `POSTGRES_MONITOR_USER/PASSWORD` | `compose config` |
| `docker-compose.homeserver.lab.yml` | backend usa role de runtime; exporter usa role de monitoramento; teto de log | `compose config` |
| `deploy/home-server/README.md` | operação do backup cifrado, SSD e réplica | revisão |
| `deploy/home-server/restore-verify-lab.sh` | verificação de restauração correspondente | `bash -n` |
| `deploy/home-server/MANUAL-OPERACAO.md` | manual operacional | revisão |
| `deploy/home-server/gasflow-backup-key-export.sh` | exportação da chave de backup | `bash -n` |
| `deploy/home-server/prepare-ssd-backup.sh` | preparação/identidade do SSD | `bash -n` |
| `deploy/home-server/whatsapp-keepalive.sh` + `.service` + `.timer` | keepalive do gateway WhatsApp | `bash -n` |
| `docker-compose.f341-homolog.yml` | overlay de homologação F3.4.1 | revisão |

### 2.2 `backup-lab.sh` — merge dos dois avanços

Produção havia evoluído para **cifra AES-256 + réplica em SSD + réplica secundária fora do VHDX**, mas nesse processo **removeu o snapshot do SQLite do WhatsApp** que `main` já possuía. Sobrescrever qualquer um dos lados perderia dado. O merge 3-way preservou:

- `pg_dump -Fc`, validação `pg_restore -l`, SHA-256;
- cifra GPG simétrica AES-256/SHA-512 com chave fora do artefato;
- réplica preferencial no SSD (identidade por marcador + `findmnt`), réplica secundária em `/mnt/c/GasFlowBackups/lab`;
- snapshot transacional do `app.db` do WhatsApp via `VACUUM INTO` + `PRAGMA quick_check`;
- retenção diária/semanal, incluindo os arquivos `gasflow_whatsapp_data_*.tar.gz`;
- saída `2` (PARCIAL) quando o PostgreSQL está íntegro mas o WhatsApp falha.

**Lacuna assumida:** o arquivo `.tar.gz` do WhatsApp ainda fica apenas no backup local, sem cifra/réplica externa. Isso não é regressão (era o comportamento de `main`), mas é uma pendência de proteção de dados.

## 3. Unificação do Compose

Havia dois projetos em execução:

| Projeto | Containers | Causa |
|---|---|---|
| `gasflow-m2-lab` | 11 | stack principal (`start-lab-stack.sh`) |
| `gasflow-hs-lab` | 1 (`cloudflared`) | overlay do quick tunnel documentado com `-p gasflow-hs-lab` e rede `external` com nome antigo |

Alterações em `docker-compose.homeserver.quicktunnel.yml`:

- comando documentado passa a usar `-p gasflow-m2-lab`;
- volume `caddy_data` declarado localmente (resolve para `gasflow-m2-lab_caddy_data`);
- `tunnel_egress` deixa de ser `external` com nome `gasflow-hs-lab_tunnel_egress` e passa a ser criada sob o projeto, com a mesma sub-rede `172.31.0.0/24`.

`docker compose ... --profile quicktunnel config -q` passou. **O container antigo não foi recriado** nesta etapa: a troca exige remover `gasflow-hs-lab-cloudflared` e subir sob `gasflow-m2-lab`, o que será feito junto da correção do túnel (Etapa C). Até lá, a stack principal continua com 11 containers e o conector permanece no projeto antigo.

## 4. Verificações executadas

| Verificação | Resultado |
|---|---|
| `pytest tests/test_server_overview.py tests/test_nginx_routing.py` | **70 passed**, 0 failed, 16,85 s |
| `docker compose ... config -q` (5 arquivos + `.env.lab` real, sem imprimir segredos) | **OK** |
| Serviços efetivos de `main` vs `/srv` | idênticos (9 serviços) |
| `bash -n` nos 5 scripts de deploy | **OK** |
| `git diff --check` | **OK** |
| Build do backend (`constraints.txt`, digest, `COPY --chown`) | 9/9 etapas concluídas; export de camadas levou ~409 s e o timeout do comando cortou o retorno. A imagem chegou a ser materializada (`571c47af583d`) e foi removida. **Runtime da imagem não verificado**: o `docker run` de fumaça travou no I/O e foi interrompido. |
| Teste de frontend alterado | **não executado** — `frontend/node_modules` ausente na árvore Windows |

Durante o build, os healthchecks da stack ficaram temporariamente `unhealthy` por saturação de I/O (contexto no OneDrive/VHDX em HDD). Nenhum serviço foi reiniciado; todos voltaram a `healthy` sozinhos após o término. O container temporário e a imagem de teste foram removidos.

## 5. Riscos e pendências abertas

1. **Túnel:** continua `Unauthorized: Tunnel not found`; o conector precisa ser recriado no projeto unificado com token/quick tunnel válido.
2. **Build reproduzível:** o conteúdo foi validado, mas o build a partir de `/mnt/c` é inviável na prática (>15 min só de contexto/export). O fluxo de release deve construir a partir de um checkout em ext4 (como `/srv`) ou de um `git archive`.
3. **Frontend:** rodar o teste alterado e o build onde houver `node_modules`.
4. **Backup do WhatsApp:** cifrar e replicar o `.tar.gz` junto do dump PostgreSQL.
5. **Produção ainda não commitada:** as mudanças estão na árvore de trabalho de `GasFlow-f8`, sem commit por ausência de autorização. O `.gitignore` modificado é pré-existente e não foi tocado.
6. **Divergência de histórico:** `main` e `release/monorepo-home-server-cloudflare` continuam sem ancestralidade comum; a igualdade é de conteúdo, não de Git.

## 6. Próximo passo recomendado

Revisar este diff e autorizar o commit da reconciliação. Em seguida, executar a Etapa B (gate completo) em ambiente com dependências instaladas e, na Etapa C, recriar o túnel já sob `gasflow-m2-lab`.