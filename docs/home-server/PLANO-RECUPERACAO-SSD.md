# PLANO DE RECUPERAÇÃO DO SSD EXTERNO (GASFLOW)

Data: 2026-12-30
Dispositivo: Mass Storage Device (serial 116AC2101219), volume Z:, ~111,77 GiB
Estado atual: CORROMPIDO, INACESSÍVEL (corrupção de sistema de arquivos + instabilidade USB)

## 1. Princípio

**PRIMEIRO PRESERVAR. DEPOIS RECUPERAR. POR ÚLTIMO RECONFIGURAR.**

Não tentar fazer o SSD voltar a funcionar em detrimento dos backups que podem estar armazenados nele. Nunca sacrificar os dados originais para recuperar o dispositivo.

## 2. Diagnóstico consolidado

| Dimensão | Situação |
|----------|----------|
| Volume Z: | Inacessível (Test-Path False, Size 0) |
| Sistema de arquivos | Corrompido (evento 55, requer verificação offline) |
| Reparo online | Aplicado (evento 130) mas corrupção persiste |
| Instabilidade USB | 273 eventos disk 51 + 10 disk 153 em 9 dias, todos no Harddisk1 |
| Re-enumeração de volume | HarddiskVolume19 → HarddiskVolume27 |
| BitLocker | Desativado (FullyDecrypted) |
| SMART | Não conclusivo (bridge USB genérico) |
| Temperatura | 31 °C |
| PowerOnHours | 3491 |

## 3. Fases de recuperação

### Fase 1 — Preservação (CONCLUÍDA)

- [x] Diagnóstico completo (somente leitura).
- [x] Identificação de backups em armazenamento saudável (C:\GasFlowBackups, C:\GasFlow-Backup-Staging).
- [x] Cópia independente (robocopy) já existe (26/12/2026): C:\GasFlowBackups\ssd-pre-encryption-20261226.
- [x] SHA256SUMS-ssd.txt e manifesto phase0-ssd-source-sha256.txt preservados.
- [x] Nenhuma operação de escrita executada no dispositivo original.

### Fase 2 — Recuperação (BLOQUEADA POR CONDIÇÃO DO DISPOSITIVO)

**Pré-condição para prosseguir:** volume Z: deve estar acessível ou imagem setor a setor deve ser criável.

Opções de recuperação (em ordem de prioridade):

1. **Testar cabo/porta/alimentação** (ação do proprietário):
   - Substituir cabo USB por um compatível e de qualidade.
   - Testar em outra porta USB (direto, sem hub).
   - Verificar alimentação adequada.
   - Verificar se o dispositivo é reconhecido com a mesma identidade.

2. **Se volume ficar acessível:**
   - Copiar dados importantes para armazenamento saudável (C:).
   - Calcular SHA-256 dos arquivos copiados.
   - Comparar hashes com referência (se disponível).
   - Registrar arquivos ilegíveis ou incompletos.
   - Não remover arquivos originais.

3. **Se volume permanecer inacessível:**
   - Avaliar criação de imagem setor a setor em outro dispositivo saudável.
   - Trabalhar sobre cópia da imagem.
   - Usar ferramentas de recuperação adequadas ao NTFS.
   - **Não executar testes intensivos de leitura** (regra de segurança).

4. **Se desconexões ocorrerem durante leitura:**
   - Interromper tentativas repetidas.
   - Recomendar recuperação profissional.

### Fase 3 — Reconfiguração (PENDENTE)

Somente após preservação e recuperação dos dados:

1. **Se dispositivo for recuperado:**
   - Verificar estabilidade por 7 dias (sem eventos disk 51/153).
   - Reaplicar ACL restritiva em D:\GasFlow-Backups.
   - Reativar tarefas agendadas do SSD (GasFlow Backup SSD).
   - Remover tarefas internas (GasFlow Backup Internal) após validação.

2. **Se dispositivo for irrecuperável:**
   - Conectar dispositivo USB novo (≥ 128 GB, USB 3.x, direto na porta).
   - Atualizar backup-ssd.identity com serial/GUID do novo dispositivo.
   - Recopiar contingência do HDD para o novo dispositivo.
   - Revalidar hashes.
   - Rodar teste de escrita/leitura/sha256sum.
   - Observar por 7 dias.

3. **Criptografia (pendente do proprietário):**
   - Gerar chave GPG (rsa3072, encr).
   - Exportar pública para deploy/home-server/backup-recipient.asc.
   - Exportar privada para 2 mídias offline distintas.
   - Ativar cifragem no backup-ssd.sh (GASFLOW_BACKUP_GPG_RECIPIENT).
   - OU habilitar BitLocker To Go (requer Windows Pro).

4. **Segunda cópia (DR — bloqueado):**
   - Requer segundo equipamento físico em outro local.
   - Ou acesso externo (WireGuard endpoint).
   - Projeto: docs/home-server/RESTIC-REMOTE-BACKUP-2026-12.md.

## 4. O que NÃO fazer

- Não formatar o SSD.
- Não inicializar o disco.
- Não criar novas partições.
- Não executar CHKDSK com /f, /r ou qualquer opção que modifique o sistema de arquivos.
- Não executar comandos de limpeza, reparticionamento ou conversão.
- Não apagar arquivos existentes.
- Não sobrescrever backups antigos.
- Não tentar reparar o sistema de arquivos antes de avaliar a saúde física e criar uma cópia ou imagem.
- Não executar testes intensivos de leitura ou escrita em um dispositivo com desconexões.
- Não salvar arquivos recuperados no próprio SSD com problema.

## 5. Critérios de conclusão

- [ ] Causa das desconexões identificada ou claramente delimitada.
- [ ] Dados recuperáveis preservados em armazenamento saudável.
- [ ] Backups importantes copiados com SHA-256 verificado.
- [ ] Integridade dos arquivos verificada.
- [ ] Restauração testada em ambiente isolado (quando possível).
- [ ] Estratégia de backup documentada.
- [ ] Limitações e perdas claramente registradas.

## 6. Limitações atuais

- Volume Z: inacessível — nenhum backup pôde ser recuperado do SSD.
- Sem imagem setor a setor (dispositivo apresenta desconexões).
- Sem chave GPG ou BitLocker (dados em texto claro nos backups existentes).
- Sem segunda cópia física independente (B1 aberto).
- Criptografia pendente (decisão do proprietário).
- Restauração de produção não automatizada (somente laboratório comprovado).
- Edição Windows Home não suporta BitLocker To Go.

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## Revalidação complementar — 2026-12-31 (somente leitura)

- Disco 1 `Mass Storage Device`, serial `116AC2101219`, 120.034.122.752 bytes, GPT Healthy/Online; partição Z: 120.016.863.232 bytes (offset 16.777.216). Volume Z: sem FileSystem, `Size 0`, `SizeRemaining 0`, `OperationalStatus Unknown`, `Test-Path Z:\` = `False`, listagem inacessível.
- Eventos (últimos 30 dias): **310** `disk 51` em Harddisk1 (aumento de 273 no diagnóstico anterior; mais recente 28/12/2026 08:15:43), 1 `disk 11`; `Ntfs 55` em Z: 29/12/2026 16:05:34 (corrupção, exige verificação offline); `Ntfs 130` 29/12/2026 16:05:30; `Ntfs 98` de 31/12/2026 referem-se a outro volume (C:), não ao SSD externo.
- Conclusão: diagnóstico anterior **confirmado e agravado**; volume Z: continua inacessível. **Desconhecido:** integridade dos dados/backups no SSD e causa raiz. Nenhum reparo, formatação, `chkdsk`, escrita, restauração ou alteração de arquivo foi realizada. Recomenda-se recuperação profissional e teste de cabo/porta somente leitura.
- Detalhes em `docs/home-server/SSD-RECHECK-Z.md`.
