# GasFlow — Backup remoto com Restic, Rest Server e WireGuard (2026-12)

- **Data:** 2026-12-26 (America/Belém, UTC-3)
- **Escopo:** terceira camada de proteção (servidor remoto independente) complementar
  ao backup local no Home Server e ao SSD externo `Z:`.
- **Tecnologias:** somente open source e gratuitas — Restic, Rest Server e WireGuard.
- **Estado desta entrega:** **Fase 0 = `BLOQUEADO POR AUSÊNCIA DE SERVIDOR REMOTO`**.
  Foram executadas apenas a auditoria somente leitura e a preparação técnica
  (documento, script de auditoria e modelos de configuração do servidor/cliente).
  **Não há proteção remota operacional.** Nada foi instalado no Home Server
  (`restic` e WireGuard continuam ausentes), nenhum serviço foi criado, nenhuma
  tarefa agendada foi alterada e `C:`/`Z:` não foram modificados.

## 1. Veredito da Fase 0

| Item | Resultado |
|---|---|
| Home Server auditado | `MARCOS-GAS` — Windows 11 Home Single Language, PowerShell 5.1.26100.10248, i3-10110U (2C/4T), 11,82 GB RAM, `C:` 627,5 GB livres, `Z:` 110,65 GB livres, LAN `192.168.0.0/24` (Wi-Fi `192.168.0.147`), gateway `192.168.0.1`, IP público observado `179.234.216.18` |
| Ferramentas | Docker Desktop 29.10.2 presente; WSL2 com `Ubuntu-24.04`; `restic`, WireGuard e `wg` **não instalados** |
| Backups locais | `verify-official-backup.ps1` → `TOTAL_DIRS=26 COMPLETE=16 INCOMPLETE=10`, `LATEST_VALID_BUNDLE=C:\GasFlowBackups\official\20261226-095324`, `SHA256_VERIFIED=OK`, `STATUS=OK`, exit 0 |
| SSD externo `Z:` | `GASFLOW-BACKUP`, NTFS, `Healthy`, 120.016.859.136 bytes (118,8 GB livres), identidade `serial=116AC2101219` / `volume_guid=27b24345-6346-4af5-99c2-1a60916597ea` confere com `backup-ssd.identity.json` |
| Cópia independente | `C:\GasFlowBackups\ssd-pre-encryption-20261226` — 11.369 arquivos, 1.074.683.217 bytes, `SHA256SUMS-ssd.txt` presente (preservada) |
| Segundo equipamento físico | **Inexistente** (informado pelo proprietário) |
| Acesso externo para WireGuard | **Indisponível** (informado pelo proprietário) |
| **Resultado da Fase 0** | **`BLOQUEADO POR AUSÊNCIA DE SERVIDOR REMOTO`** |

Motivo: a arquitetura exige um segundo equipamento físico, independente do Home
Server, com Linux, armazenamento próprio e endpoint alcançável para o WireGuard.
O proprietário confirmou que não existe segundo equipamento nem acesso externo.
A regra do projeto é clara: não considerar pasta, container, VM, volume do próprio
Home Server ou serviço de terceiro pago como backup remoto; sem segundo
equipamento, executar apenas auditoria e preparação técnica e **não declarar** a
terceira camada operacional.

## 2. Evidências da Fase 0

- Auditoria reproduzível (somente leitura):
  `powershell -ExecutionPolicy Bypass -File deploy\remote-backup\audit-remote-backup-readiness.ps1`
- Log da execução: `C:\ProgramData\GasFlow\logs\remote-backup\phase0-audit-20261226-135243.log`
  (pasta com ACL restrita: `SYSTEM`, `Administradores`, `marcos gas`).
- Verificação oficial: `deploy/home-server/verify-official-backup.ps1` → exit 0,
  `STATUS=OK`, `SHA256_VERIFIED=OK`.
- O script de auditoria não instala nada, não altera backup, não cria tarefa e não
  imprime segredo. Exit 0 = auditoria concluída; o veredito fica no log.

### 2.1 Pontos de atenção observados (sem alteração)

- `GasFlow Official SSD Sync`: última execução 13:34:15, result `6`
  (`ENCRYPTION_REQUIRED`, bloqueio da fase do SSD documentado em
  `FINALIZACAO-SSD-RESTORE-2026-12.md` §13). Mantido como está.
- `GasFlow Backup Internal` / `Watchdog`: Ready com `2147942667`; não foram tocados.
- `GasFlow Official Backup`: Ready, última 07:50:09 result `1` (sucesso), próxima
  27/12 03:15.
- `C:\ProgramData\GasFlow\remote-backup\` ainda **não existe**; apenas
  `C:\ProgramData\GasFlow\logs\remote-backup\` foi criado para o log da Fase 0.

## 3. Arquitetura alvo (projetada, não implantada)

```
CAMADA 1  HOME SERVER (Windows 11 Home Single Language, MARCOS-GAS)
          backup local oficial verificado -> C:\GasFlowBackups\official\<bundle>
          Restic (cliente) le somente bundle STATUS=COMPLETO + SHA-256 valido
              |
              |  tunel WireGuard (UDP 51820), AllowedIPs apenas 10.77.0.1/29
              v
CAMADA 2  SERVIDOR REMOTO (Linux Debian/Ubuntu LTS, outra rede, outro endereco)
          rest-server em 10.77.0.1:8000, --append-only --private-repos
          repositorios em /srv/gasflow-backups/repositories
          logs em /var/log/gasflow-backup
              |
              v
          repositorio cifrado pelo Restic (senha so no Home Server, via DPAPI)

CAMADA 3  SSD EXTERNO Z: (GASFLOW-BACKUP) — independente, preservado sem mudanca
```

Fluxo de dados do backup remoto: o Restic cifra localmente, deduplica e envia
somente blocos novos pelo túnel. O servidor remoto recebe dados já cifrados e não
conhece a senha do repositório. O Rest Server não fica exposto à internet: escuta
apenas no IP privado do WireGuard (`10.77.0.1:8000`).

## 4. Fase 1 — projeto de rede WireGuard (pronto para aplicar)

| Parâmetro | Valor |
|---|---|
| Rede VPN | `10.77.0.0/29` (fora da LAN `192.168.0.0/24`, do Docker/WSL `172.16.0.0/12` e da rede virtual `192.168.56.0/24`) |
| Servidor remoto | `10.77.0.1/29`, `ListenPort 51820/UDP` |
| Home Server | `10.77.0.2/29`, inicia a conexão, `PersistentKeepalive = 25` |
| Rotas | somente `AllowedIPs = 10.77.0.1/32` no Home Server e `10.77.0.2/32` no servidor; sem rota padrão e sem acesso à LAN remota |
| Porta do Rest Server | `TCP 8000` aceita apenas em `wg0`, apenas de `10.77.0.2` |
| Porta pública | somente `UDP 51820` e a porta de administração SSH do servidor |
| Chaves | um par de chaves próprio por peer, gerado no equipamento; nunca versionado |
| Reconexão | keepalive do Home Server + `Restart=on-failure` do serviço; `Requires=wg-quick@wg0` |

Modelos sem chaves criados em `deploy/remote-backup/server/`:
`wg0-server.conf.example`, `wg0-home.conf.example`, `nftables-gasflow-backup.conf`.

Testes obrigatórios quando houver servidor (todos **NÃO EXECUTADOS**): handshake
WireGuard, ping entre `10.77.0.1` e `10.77.0.2`, tabela de rotas sem rota padrão
pela VPN, reconexão após queda, perda temporária de internet, confirmação de que
a porta `8000/TCP` não responde na interface pública.

## 5. Fase 2 — servidor remoto (modelos criados, não executados)

Requisitos: Debian ou Ubuntu Server LTS; outro equipamento físico em outro local;
Linux com armazenamento próprio saudável; conexão estável; possibilidade de ficar
ligado continuamente; endpoint WireGuard alcançável (porta UDP 51820 ou
redirecionamento) e sem CGNAT bloqueando o servidor. **Nenhum desses requisitos
pode ser verificado hoje**, porque o equipamento não existe.

Estrutura planejada:

| Caminho | Papel |
|---|---|
| `/srv/gasflow-backups/repositories/` | repositórios Restic (`gasflow-pilot`, `gasflow-production`), dono `gasflow-backup`, modo 0700 |
| `/var/log/gasflow-backup/` | logs do rest-server e do sistema, rotação semanal com 12 cópias |
| `/etc/gasflow-backup/htpasswd` | autenticação do Rest Server (hash bcrypt, dono root:gasflow-backup, 0640) |
| `/etc/wireguard/wg0.conf` | configuração WireGuard (0600) |

Usuário de sistema dedicado: `gasflow-backup`, sem shell de login e sem
privilégios administrativos. O serviço roda como esse usuário, com
`ProtectSystem=strict`, `NoNewPrivileges=true`, `PrivateTmp=true`, escrita restrita
a `/srv/gasflow-backups` e `/var/log/gasflow-backup`.

Artefatos criados:

- `deploy/remote-backup/server/install-remote-node.sh` — instala pacotes
  (`wireguard`, `rest-server`, `nftables`, `apache2-utils`, `logrotate`), cria o
  usuário, diretórios, unit e rotação de logs; **não mexe em firewall nem em
  disco**; validado com `bash -n` e não executado.
- `deploy/remote-backup/server/gasflow-rest-server.service` — systemd:
  `rest-server --listen 10.77.0.1:8000 --path /srv/gasflow-backups/repositories --append-only --private-repos --htpasswd /etc/gasflow-backup/htpasswd`.

## 6. Fase 3 — segurança do repositório (configuração planejada)

- `--append-only`: impede que o cliente de upload apague ou altere snapshots e
  pacotes. `forget` e `prune` **não** funcionam com a credencial de upload.
- `--private-repos`: cada usuário só acessa os próprios repositórios; exige
  autenticação (`htpasswd`).
- Autenticação do Rest Server: usuário `gasflow-upload`, senha forte, hash bcrypt
  gerado interativamente (`htpasswd -B`).
- Senha de criptografia do Restic: **diferente** da senha do Rest Server, gerada
  em cerimônia interativa e entregue somente ao proprietário; nunca vai para Git,
  `.env`, script, log, documentação, backup sem cifra ou diretório compartilhado.
- No Windows, a senha Restic será protegida por **DPAPI** (`ProtectedData`,
  escopo `CurrentUser`, do usuário que executa a tarefa) e usada via
  `RESTIC_PASSWORD_COMMAND`, nunca em argumento de linha de comando. A senha do
  Rest Server seguirá o mesmo mecanismo (`RESTIC_REST_USERNAME` /
  `RESTIC_REST_PASSWORD`). Se a cerimônia interativa não for possível, **não
  improvisar**: registrar a limitação.
- Manutenção (`forget`/`prune`) fica para identidade administrativa separada,
  executada manualmente no servidor remoto, fora da tarefa de backup. **Sem
  exclusão automática nesta fase.**

## 7. Fase 4 — cliente Restic no Windows (não executado)

Plano (só depois de haver servidor): instalar versão estável oficial do Restic
para Windows, conferir hash/assinatura, versão e arquitetura; criar
`C:\ProgramData\GasFlow\remote-backup\{config,scripts,logs,state,tests}` com ACL
restrita; instalar WireGuard for Windows com o perfil `wg0`. O cliente consome
somente bundles oficiais com `STATUS=COMPLETO` e `SHA256SUMS`/`MANIFEST.sha256`
válidos; nunca lê arquivos do banco em execução. Modelo de configuração sem
segredos: `deploy/remote-backup/client/remote-backup.config.example.json`
(validado como JSON).

## 8. Fases 5 e 6 — piloto e restore de homologação (não executados)

Repositório separado `gasflow-pilot`, destino de restore
`C:\GasFlowBackups\remote-restore-test\`. Sequência: arquivos de teste → SHA-256 na
origem → `restic init` → backup pela VPN → `restic snapshots` → `restic check`
(`--read-data`) → restore isolado → novos SHA-256 → comparação → evidências.
Depois, cópia do bundle `20261226-095324` sem mover o original. Critério: snapshot
encontrado, check aprovado, restore concluído, hashes iguais, nenhum arquivo
original alterado, nenhum arquivo de produção ou SSD sobrescrito.

## 9. Fase 7 — backup oficial remoto (não executado)

Repositório definitivo `gasflow-production`. Rotina futura: backup oficial local
→ confirmar `STATUS=OK` → localizar bundle mais recente completo → validar
manifesto/hashes → `restic backup` com tag `bundle:<id>` e `host:MARCOS-GAS` →
confirmar snapshot → registrar bytes transferidos, duração e exit code → validação
de integridade. O identificador do bundle em tag permite relacionar snapshot e
origem.

## 10. Fase 8 — automação (especificação; tarefa não criada)

Tarefa nova e independente `GasFlow Remote Backup (Restic)`, inicialmente manual;
ativação agendada só após homologação e autorização. Requisitos: executar após o
backup oficial; checar bundle completo; checar WireGuard e Rest Server; backup
incremental; validar resultado; logs em
`C:\ProgramData\GasFlow\logs\remote-backup\`; lock exclusivo em
`C:\ProgramData\GasFlow\remote-backup\state\remote-backup.lock` com remoção segura
de lock obsoleto; timeout de 120 min; no máximo 2 retentativas com espera;
`MultipleInstances=IgnoreNew`. Exit codes propostos:

| Exit | Significado |
|---|---|
| 0 | `REMOTE_BACKUP_OK` ou `UP_TO_DATE` |
| 2 | erro de configuração/identidade |
| 3 | WireGuard sem handshake / sem conexão |
| 4 | Rest Server indisponível |
| 5 | bundle oficial ausente ou inválido |
| 6 | outra execução em andamento (lock) |
| 7 | autenticação/repositório recusado |
| 8 | falha de integridade no check |
| 9 | timeout ou retentativas esgotadas |
| 10 | espaço remoto insuficiente |

As tarefas existentes (`GasFlow Official Backup`, `GasFlow Official SSD Sync`,
`GasFlow Backup Internal`, `GasFlow Official Backup Watchdog`) não serão
modificadas; o SSD continua independente da rotina remota.

## 11. Fase 9 — retenção e capacidade (política; não aplicada)

Inicialmente **nenhuma exclusão automática**. Política administrativa separada,
manual e restrita: snapshots diários; manter 7 diários, 4 semanais e 6 mensais;
capacidade mínima remota com alerta em 80% e bloqueio de upload abaixo de 50 GB
livres; verificar `restic check` antes de qualquer remoção; manter ao menos uma
cópia completa do bundle mais recente em cada retenção. `append-only` não protege
contra ransomware que use a credencial de upload nem contra esgotamento de
espaço — por isso monitoramento e manutenção separados.

## 12. Fase 10 — monitoramento (estados definidos; não implantado)

Estados: `HEALTHY`, `WARN`, `FAILED`, `NO_CONNECTION`, `REMOTE_STORAGE_FULL`,
`INTEGRITY_ERROR`, `RESTORE_NOT_VERIFIED`. Indicadores: último backup local, último
backup remoto, último snapshot, último `restic check`, estado WireGuard,
disponibilidade do Rest Server, espaço livre remoto, quantidade de snapshots,
falhas consecutivas e último restore homologado. Logs locais em
`C:\ProgramData\GasFlow\logs\remote-backup\`; remotos em
`/var/log/gasflow-backup/`. Nunca registrar credenciais ou chaves.

## 13. Fase 11 — testes de resiliência (matriz; não executados)

| # | Cenário | Resultado esperado | Estado |
|---|---|---|---|
| 1 | Home Server sem internet | exit 3, estado `NO_CONNECTION`, sem corrupção | NÃO EXECUTADO |
| 2 | Servidor remoto desligado | exit 4, retry limitado, alerta | NÃO EXECUTADO |
| 3 | WireGuard desconectado | exit 3 | NÃO EXECUTADO |
| 4 | Rest Server indisponível | exit 4 | NÃO EXECUTADO |
| 5 | Senha de repositório incorreta | exit 7, sem alterar repositório | NÃO EXECUTADO |
| 6 | Execução concorrente | exit 6, lock respeitado | NÃO EXECUTADO |
| 7 | Armazenamento remoto quase cheio | exit 10 / `REMOTE_STORAGE_FULL` | NÃO EXECUTADO |
| 8 | Processo interrompido no upload | retomada consistente no próximo ciclo | NÃO EXECUTADO |
| 9 | Reinício do cliente Windows | retoma; lock obsoleto removido com segurança | NÃO EXECUTADO |
| 10 | Reinício do servidor remoto | serviço volta; VPN reconecta | NÃO EXECUTADO |
| 11 | Restore em diretório limpo | hashes iguais | NÃO EXECUTADO |
| 12 | `restic check --read-data` integral | aprovado | NÃO EXECUTADO |

Nenhum teste pode tocar banco de produção, corromper o repositório oficial ou
alterar o SSD.

## 14. Fase 12 — documentação e artefatos

Criados neste ciclo:

- `docs/home-server/RESTIC-REMOTE-BACKUP-2026-12.md` (este documento).
- `deploy/remote-backup/audit-remote-backup-readiness.ps1`.
- `deploy/remote-backup/server/install-remote-node.sh`.
- `deploy/remote-backup/server/gasflow-rest-server.service`.
- `deploy/remote-backup/server/wg0-server.conf.example`.
- `deploy/remote-backup/server/wg0-home.conf.example`.
- `deploy/remote-backup/server/nftables-gasflow-backup.conf`.
- `deploy/remote-backup/client/remote-backup.config.example.json`.

Atualizados com seção datada: `docs/home-server/BACKUP_SSD.md`,
`docs/home-server/BACKUP_AUTOMATION.md`,
`docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md`,
`docs/PLANO-EXECUCAO-ONDAS.md`.

Validações executadas: `bash -n` no script do servidor (OK), parser PowerShell 5.1
no script de auditoria (OK), `python -m json.tool` no modelo JSON (OK), execução
real do script de auditoria (exit 0, somente leitura), `verify-official-backup.ps1`
(exit 0). Sem segredos no diff.

## 15. Critérios de conclusão (§18 da missão)

| # | Critério | Estado |
|---|---|---|
| 1 | Segundo servidor físico independente | BLOQUEADO (não existe) |
| 2 | Armazenamento remoto saudável | NÃO EXECUTADO |
| 3 | WireGuard operacional | NÃO EXECUTADO (modelos criados) |
| 4 | Rest Server não exposto publicamente | NÃO EXECUTADO (projetado) |
| 5 | Append-only comprovado | NÃO EXECUTADO (configurado no modelo) |
| 6 | Repositório Restic inicializado | NÃO EXECUTADO |
| 7 | Criptografia Restic comprovada | NÃO EXECUTADO |
| 8 | Senha de recuperação guardada pelo proprietário | PENDENTE DO PROPRIETÁRIO |
| 9 | Backup piloto enviado | NÃO EXECUTADO |
| 10 | `restic check` aprovado | NÃO EXECUTADO |
| 11 | Restore isolado aprovado | NÃO EXECUTADO |
| 12 | Bundle oficial enviado | NÃO EXECUTADO |
| 13 | Integridade do bundle remoto comprovada | NÃO EXECUTADO |
| 14 | Rotina automatizada homologada | NÃO EXECUTADO (especificada) |
| 15 | SSD externo preservado e independente | VALIDADO (inalterado nesta auditoria) |
| 16 | Documentação atualizada | CONCLUÍDO |
| 17 | Git sincronizado | CONCLUÍDO (ver §16) |

Implantação **não concluída** — não declarar 100%.

## 16. Fase 13 — Git

Commits pequenos e descritivos nesta fase, push normal para `main`, sem force-push.
Estado final está registrado no fechamento do ciclo em
`docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §14.

## 17. Pendências e próxima ação

1. **Proprietário:** providenciar um segundo equipamento físico em outro local
   (Linux, armazenamento próprio, ligado continuamente, com endpoint WireGuard
   alcançável — IP público ou redirecionamento UDP 51820, sem CGNAT restritivo).
   Sem isso a Fase 0 permanece `BLOQUEADO POR AUSÊNCIA DE SERVIDOR REMOTO`.
2. Quando houver o equipamento: preencher modelo de rede (endpoint e chaves),
   executar Fases 1–2, cerimônia interativa da senha Restic e do `htpasswd`,
   Fases 3–8, testes de resiliência (Fase 11) e só então ativar a tarefa agendada.
3. Permanecem também as pendências anteriores do SSD (`AUTORIZO CRIPTOGRAFAR Z:`,
   edição suportada ou GPG, cerimônia de recovery password) e demais itens do
   relatório final do ciclo anterior.
4. **Não improvisar** "servidor remoto" no próprio Home Server, em container, VM
   local ou serviço gratuito de terceiro.
