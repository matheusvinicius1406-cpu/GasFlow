# Auditoria e consolidação do repositório — 27/11/2026

Escopo: explicar as "mais de 2.000 alterações pendentes", classificar o que
existe, limpar o que é descartável com segurança e dizer com precisão o estado
do Git. Nada aqui foi inferido: todos os números vêm de comandos executados.

## 1. Topologia real

O diretório de trabalho (`automação zap`) **não** é um repositório. O repo é
`GasFlow/`, com **9 worktrees** registradas no mesmo `.git`:

| Worktree | Branch | HEAD |
|---|---|---|
| `GasFlow` | `sec-02-whatsapp-gateway` | `bc41c68` |
| `GasFlow-cve-fix` | `fix/security-body-parser-cve` | `3247952` |
| `GasFlow-d2-qr-implementation` | `GasFlow-d2-qr-implementation` | `599e2d3` |
| `GasFlow-freebuff` | `parallel/freebuff-mobile-p0` | `92e3d50` |
| `GasFlow-integration` | `feature/d2-qr-device-binding-v2` | `b4205a4` |
| `GasFlow-integration/GasFlow-d2-qr-binding` | detached | `599e2d3` |
| `GasFlow-integration/mobile-worktree` | detached | `599e2d3` |
| `GasFlow-m2-global` | `campaign/m2-global-50pct` | `58642aa` |
| `GasFlow-opencode` | `parallel/opencode-data` | `d256ac6` |

Remote: `https://github.com/matheusvinicius1406-cpu/GasFlow.git`.

## 2. De onde vêm as "2.000 alterações"

Somando o `git status --porcelain` de todas as worktrees: **1.397 entradas**.
A distribuição desmente a leitura de "2.000 arquivos de código alterados":

| Origem | Entradas | O que é de fato |
|---|---:|---|
| `GasFlow-d2-qr-implementation` | 1.389 | 1.378 **deleções fantasma** + 11 untracked |
| `GasFlow-m2-global` | 6 | 4 artefatos locais + 1 overlay real + 1 diretório vazio |
| `GasFlow-integration` | 2 | 2 worktrees aninhadas (diretórios com `.git` próprio) |
| `GasFlow`, `cve-fix`, `freebuff`, `opencode` | 0 | limpos |

### 2.1 As 1.378 deleções fantasma

A worktree `GasFlow-d2-qr-implementation` **não tem arquivo `index`**
(`.git/worktrees/GasFlow-d2-qr-implementation/index` inexistente) e tem apenas
236 arquivos em disco contra 1.398 no commit `599e2d3`. É um checkout parcial
interrompido, não trabalho apagado:

- `git ls-files` → 0 arquivos;
- nenhum arquivo untracked além de cópias do próprio HEAD;
- o commit `599e2d3` é ancestral da campanha M2 e está íntegro no `.git`.

**Nada foi perdido.** A worktree é descartável, mas não foi removida sem
autorização explícita.

### 2.2 As worktrees aninhadas

`GasFlow-integration/GasFlow-d2-qr-binding` e
`GasFlow-integration/mobile-worktree` (497 arquivos) aparecem como untracked
porque contêm `.git` próprio. Ambas estão em `599e2d3` (detached), já contido
na campanha. Também não há trabalho único ali.

## 3. Divergência com o remoto — **bloqueador**

`git fetch` em 27/11 revelou **forced updates** em `main` e em outras branches:

```
+ 2946e59...ce4f5d4 main -> origin/main (forced update)
```

- `origin/main` = `ce4f5d4` (491 commits);
- `main` local = `656d2de` (427 commits);
- `git merge-base origin/main main` → **vazio**: históricos não relacionados.

O motivo está documentado em `docs/security/repository-hygiene.md`: em
**2026-11-23 o histórico foi reescrito** para remover bancos de contatos,
listas de exportação e uma credencial padrão embutida em Compose.

`origin/main` já contém a consolidação da campanha M2, o gateway `sec-02` e o
fix do CVE:

```
ce4f5d4 Integra o registro do fix do CVE-2026-111181
40d68ae Integra o gateway WhatsApp sec-02 e a documentacao de readiness
6fd0417 Consolida a campanha M2 (50 pct global) na main
```

### Por que a campanha local NÃO foi promovida para `main`

`git diff origin/main campaign/m2-global-50pct` = 74 arquivos:

- 69 arquivos em `data/` — **dados reais de clientes**
  (`data/export-broadcast/*.txt`, `data/pendentes-renomeacao-*.json`,
  `data/renomeador-ia-*.json`, ~422 mil linhas);
- `docker-compose.homeserver.quicktunnel.yml` (único artefato novo e legítimo);
- `.gitignore` e 1 teste — versões **mais antigas** que as de `origin/main`
  (a campanha ainda afirma que `app.db` deve ficar rastreado; `origin/main`
  já corrigiu isso).

Promover a campanha reintroduziria PII no `main`. **Não foi feito.**

## 4. Limpeza executada (worktree `GasFlow-m2-global`)

| Arquivo/pasta | Classificação | Ação | Justificativa |
|---|---|---|---|
| `data/prototype-contacts/app.db` + 3 backups | dado operacional/PII | `git rm --cached` (arquivos mantidos no disco) | já removido do histórico em 2026-11-23; não pode voltar ao índice |
| `deploy/home-server/*.identity` | credencial de backup | ignorado | lidas por `source` nos scripts, nunca versionadas |
| `deploy/home-server/.env.lab.broken-m223` | env quebrado/temporário | ignorado | resto de execução |
| `backend/.pip-bootstrap/` | cache regenerável | ignorado | shim local de pip |
| `backend/ ` (diretório vazio com espaço no nome) | artefato de comando | `rmdir` | vazio, sem conteúdo |
| `docker-compose.homeserver.quicktunnel.yml` | infraestrutura real | versionado | overlay do perfil `quicktunnel` |
| `.gitignore` | configuração | atualizado | cobre os itens acima |

Fora do repositório (não versionado, portanto fora do escopo de commit): ~40
pastas `evidence-*` e logs (`pytest-*.log`, `npm-*.log`) na raiz do workspace.
Não foram apagados.

## 5. Home Server

- `docker compose config -q` da pilha de 5 arquivos com `--profile quicktunnel`
  e `--env-file deploy/home-server/.env.lab` → **exit 0** (YAML/overlay válidos).
- Daemon Docker **não está rodando** nesta máquina no momento da auditoria →
  estado de containers, healthchecks e rotas é **BLOCKED**, não revalidado.
- Os resultados de homologação de 09–26/11 continuam apenas como histórico.

## 6. Testes

Ver `docs/reports/audits/2026-11-27-test-run.md` (execução na árvore de
`origin/main`, não na campanha obsoleta).

## 7. Resolução aplicada em 27/11 (segunda etapa)

- `main` local alinhada à remota (`54ad4ac`), com o SHA antigo preservado em
  `archive/main-local-pre-sync-20261127` -> `656d2de` (também enviada ao
  remoto). `main` não era usada por nenhuma worktree no momento da troca.
- Worktree `GasFlow-d2-qr-implementation`: provado que os 236 arquivos em
  disco eram idênticos byte a byte aos blobs de `599e2d3` (0 arquivos
  exclusivos, 0 divergentes). Backup em
  `GasFlow-backups/GasFlow-d2-qr-implementation-20261127/`, checkout íntegro
  recriado no mesmo caminho e branch reanexada.
- Worktrees aninhadas `GasFlow-integration/GasFlow-d2-qr-binding` e
  `.../mobile-worktree`: mesmo defeito (índice ausente, 0 arquivos exclusivos).
  Backups em `GasFlow-backups/integration-*-20261127/` e registros removidos.
- Resultado: **7 worktrees, todas com `git status` vazio**. O volume fantasma
  de 1.391 entradas caiu para 0. Nenhuma branch foi apagada.
