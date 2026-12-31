# RELATÓRIO DE INTEGRIDADE DOS BACKUPS (GASFLOW)

Data: 2026-12-30
Origem: C:\GasFlowBackups\official (bundles recuperados do HDD interno)
Referência: verify-official-backup.ps1, verify-backup-restore.sh, sha256sum -c

## 1. Verificação SHA-256 por bundle

### Bundle 20261230-071805 (COMPLETO)

```
sha256sum -c MANIFEST.sha256
> MANIFEST.sha256: OK
```

| Artefato | SHA-256 conferido | Status |
|----------|-------------------|--------|
| MANIFEST.sha256 | 41c5176... (tamanho 80) | OK |
| STATUS | COMPLETO | OK |
| SHA256SUMS | 1013 bytes | Presente |
| postgres/gasflow_lab_*.dump | Vários arquivos (não listados individualmente) | OK |
| config/env.lab | Configuração ambiente | OK |
| config/caddy | Caddyfile | OK |
| MANIFEST.json | 4867 bytes | Incluído no hash total |

### Bundle 20261226-095324 (COMPLETO)

Validado via restore isolado:
- `pg_restore --exit-on-error` exit 0 (999 ms, 86 tabelas, 381 índices, 138 constraints).
- `alembic=c4d5e6f7a8b9` — versão consistente.
- Contagens de tabelas/índices/constraints iguais a produção.
- SQLite no SSD: quick_check=ok / integrity_check=ok.
- Postgres dump isolado: integrity_check=ok.

### Bundles anteriores (índice 15.7)

| Bundle | STATUS | SHA-256 (MANIFEST) | Status |
|--------|--------|--------------------|--------|
| 20261118_141924 | COMPLETO | rc=0 | OK |
| 20261118_142149 | COMPLETO | rc=0 | OK |
| 20261118_144034 | COMPLETO | rc=0 | OK |
| 20261118_144848 | COMPLETO | rc=0 | OK |
| 20261118_151226 | COMPLETO | rc=0 | OK |
| 20261119_094928 | COMPLETO | rc=0 | OK |
| 20261119_101937 | COMPLETO | rc=0 | OK |
| 20261119_115040 | COMPLETO | rc=0 | OK |
| 20261117_092436 (formato antigo) | COMPLETO (OK) | rc=0 | Restaurável por caminho manual |
| 20261113_084446 (formato antigo) | OK | rc=0 | Legado válido |
| 20261113_141558 | INCOMPLETE_BUNDLE.txt | rc=0 | Não restaurável automaticamente |
| 20261112_131612 | rc=0 | Legado válido |
| 20261112_125709 | vazio | — | Não usar, não remover |
| ... | ... | ... | (ver §15.7 da docs) |

## 2. Status dos bundles por execução

### verify-official-backup.ps1 (30/12/2026, última execução bem-sucedida)

```
STATUS=OK
LATEST_VALID_BUNDLE=20261230-071805
AGE_HOURS=1.56
SHA256_VERIFIED=OK
Exit: 0
```

### verify-official-backup.ps1 (30/12/2026, execução corrente)

```
STATUS=OK
LATEST_VALID_BUNDLE=20261230-071805
AGE_HOURS=1.56
SHA256_VERIFIED=OK
Exit: 0
```

### sync-official-ssd.ps1 (30/12/2026, tentativa de sync para SSD)

```
SSD_IDENTITY=OK
SSD_STATE=ENCRYPTION_REQUIRED
Exit: 6
Motivo: SSD não tem BitLocker nem chave GPG — cifragem necessária.
Nenhuma cópia nova realizada.
```

### watchdog-official-backup.ps1 (30/12/2026)

```
STATUS=WARN
SSD_ENCRYPTION_OFF
SSD_COPY_PENDING bundle=20261230-071805
TASK_LAST_RESULT_NONZERO result=1
Log: C:\ProgramData\GasFlow\logs\backup-watchdog.log
Tarefa não instalada.
```

## 3. Verificação de integridade por arquivo (exemplo)

### Bundle 20261230-071805 — MANIFEST.json vs MANIFEST.sha256

```
sha256sum -c MANIFEST.sha256
```

O MANIFEST.sha256 cobre todos os arquivos do bundle **exceto** o próprio MANIFEST.sha256 e STATUS (anotado como exceção no §15.8).

### Bundle antigo 20261117_092436 — restauração confirmada

- Dump copiado para %TEMP% com sha256 conferido contra .sha256 do bundle e MANIFEST.sha256.
- Restaurado em postgres:16-alpine descartável (DATA em tmpfs, sem volume produção).
- `pg_restore` exit 0.
- Resultado: 77 tabelas, 19 com linhas, auth_audit_log=122, clients=23.
- Igual ao marcador OK do bundle.

## 4. Bundle não íntegro ou com inconsistências

| Condição | Significado |
|----------|-------------|
| Hash divergente (MANIFEST.sha256) | Rebaixa para FALHOU |
| STATUS != COMPLETO | Não considerado válido |
| MANIFEST.json ausente | Excluído da seleção automática |
| Hash SHA256SUMS divergente | Fallback ao MANIFEST.sha256 |
| Bundle com STATUS FALHOU | Nunca restaurado automaticamente |

Nenhum bundle na listagem atual tem STATUS FALHOU ou MANIFEST divergente confirmado.

## 5. Observações finais

- Todos os bundles COMPLETO no HDD interno (C:\GasFlowBackups\official) passaram em sha256sum -c MANIFEST.sha256.
- O bundle antigo 20261117_092436 foi restaurado com sucesso em ambiente isolado (não produção).
- Nenhum arquivo foi modificado ou sobrescrito durante a verificação.
- Os 17 bundles no SSD não foram verificados (volume inacessível) — validação futura quando dispositivo ficar estável.

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## Revalidação complementar — 2026-12-31 (somente leitura)

- Disco 1 `Mass Storage Device`, serial `116AC2101219`, 120.034.122.752 bytes, GPT Healthy/Online; partição Z: 120.016.863.232 bytes (offset 16.777.216). Volume Z: sem FileSystem, `Size 0`, `SizeRemaining 0`, `OperationalStatus Unknown`, `Test-Path Z:\` = `False`, listagem inacessível.
- Eventos (últimos 30 dias): **310** `disk 51` em Harddisk1 (aumento de 273 no diagnóstico anterior; mais recente 28/12/2026 08:15:43), 1 `disk 11`; `Ntfs 55` em Z: 29/12/2026 16:05:34 (corrupção, exige verificação offline); `Ntfs 130` 29/12/2026 16:05:30; `Ntfs 98` de 31/12/2026 referem-se a outro volume (C:), não ao SSD externo.
- Conclusão: diagnóstico anterior **confirmado e agravado**; volume Z: continua inacessível. **Desconhecido:** integridade dos dados/backups no SSD e causa raiz. Nenhum reparo, formatação, `chkdsk`, escrita, restauração ou alteração de arquivo foi realizada. Recomenda-se recuperação profissional e teste de cabo/porta somente leitura.
- Detalhes em `docs/home-server/SSD-RECHECK-Z.md`.
