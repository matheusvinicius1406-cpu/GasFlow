# INVENTÁRIO DE BACKUPS RECUPERADOS (GASFLOW)

Data: 2026-12-30
Origem: C:\GasFlowBackups\official (cópia independente no HDD interno)
SSD externo (Z:): INACESSÍVEL — corrupção de sistema de arquivos

## 1. Backups encontrados no armazenamento saudável (HDD interno)

### C:\GasFlowBackups\official (bundles v2)

| Bundle | STATUS | Conteúdo | Observação |
|--------|--------|----------|------------|
| 20261230-071805 | COMPLETO | postgres/, whatsapp/, config/, manifest.json, MANIFEST.sha256 | Mais recente |
| 20261229-080055 | COMPLETO | idem | |
| 20261228-142635 | COMPLETO | idem | |
| 20261228-091949 | COMPLETO | idem | |
| 20261226-174143 | COMPLETO | idem | |
| 20261226-095324 | COMPLETO | idem | Validado (restore isolado OK) |
| 20261226-090734 | COMPLETO | idem | |
| 20261226-075907 | COMPLETO | idem | |
| 20261225-130211 | COMPLETO | idem | |
| 20261225-130131 | COMPLETO | idem | |

### C:\GasFlow-Backup-Staging\GasFlow-Backups (bundles históricos, formato antigo)

17 diretórios (9 COMPLETO, 5 legados válidos, 1 incompleto, 1 sem manifesto, 1 vazio).
Ver docs/home-server/BACKUP_SSD.md §15.7 para inventário completo.

### Outras localizações

| Local | Conteúdo | Status |
|-------|----------|--------|
| C:\GasFlowBackups\desktop | Backup desktop | Disponível |
| C:\GasFlowBackups\whatsapp-sessions | Sessões WhatsApp | Disponível |
| C:\GasFlowBackups\apps | Backups de apps | Disponível |
| C:\GasFlowBackups\env-backups | Backups de .env | Disponível |
| C:\GasFlowBackups\lab | Backup do laboratório | Disponível |

## 2. Backups recuperados do SSD

**Nenhum backup pôde ser recuperado do SSD externo (Z:)**, pois o volume está inacessível devido a corrupção de sistema de arquivos.

A última cópia independente (robocopy) foi feita em 26/12/2026:
- Destino: C:\GasFlowBackups\ssd-pre-encryption-20261226
- Arquivos: 11.368
- Tamanho: 1.022,75 MiB
- Falhas: 0
- SHA256SUMS-ssd.txt + manifesto phase0-ssd-source-sha256.txt preservados

## 3. Backups no SSD (não recuperáveis atualmente)

- 24 diretórios históricos/legados + 20261225-130211 no SSD (Z:\GasFlowBackups\official\).
- Bundles com STATUS=COMPLETO no SSD não puderam ser verificados (volume inacessível).
- Hashes e manifests preservados na cópia independente (C:\GasFlowBackups\ssd-pre-encryption-20261226).

## 4. Observação sobre integridade

- O bundle mais recente no HDD interno (20261230-071805) tem STATUS=COMPLETO.
- verify-official-backup.ps1 reportou STATUS=OK, LATEST_VALID_BUNDLE=20261230-071805, AGE_HOURS ~1.56 em 30/12/2026.
- Nenhum bundle foi removido, sobrescrito ou modificado nesta operação.

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## Revalidação complementar — 2026-12-31 (somente leitura)

- Disco 1 `Mass Storage Device`, serial `116AC2101219`, 120.034.122.752 bytes, GPT Healthy/Online; partição Z: 120.016.863.232 bytes (offset 16.777.216). Volume Z: sem FileSystem, `Size 0`, `SizeRemaining 0`, `OperationalStatus Unknown`, `Test-Path Z:\` = `False`, listagem inacessível.
- Eventos (últimos 30 dias): **310** `disk 51` em Harddisk1 (aumento de 273 no diagnóstico anterior; mais recente 28/12/2026 08:15:43), 1 `disk 11`; `Ntfs 55` em Z: 29/12/2026 16:05:34 (corrupção, exige verificação offline); `Ntfs 130` 29/12/2026 16:05:30; `Ntfs 98` de 31/12/2026 referem-se a outro volume (C:), não ao SSD externo.
- Conclusão: diagnóstico anterior **confirmado e agravado**; volume Z: continua inacessível. **Desconhecido:** integridade dos dados/backups no SSD e causa raiz. Nenhum reparo, formatação, `chkdsk`, escrita, restauração ou alteração de arquivo foi realizada. Recomenda-se recuperação profissional e teste de cabo/porta somente leitura.
- Detalhes em `docs/home-server/SSD-RECHECK-Z.md`.
