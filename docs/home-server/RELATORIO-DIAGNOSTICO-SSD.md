# RELATÓRIO DE DIAGNÓSTICO DO SSD EXTERNO (GASFLOW)

Data de diagnóstico: 2026-12-30
Sistema: Windows 11 Home Single Language (build 26300)
Host: MARCOS-GAS (marcos gas, administrador)

## 1. Identificação do dispositivo

| Campo | Valor |
|-------|-------|
| Fabricante / Modelo | Mass Storage Device (adaptador USB genérico) |
| Serial do disco (USBSTOR) | 116AC2101219 |
| Número de disco (Windows) | Disk 1 |
| Interface | USB (adaptador SATA-USB) |
| Tipo de mídia | Unspecified (bridge USB) |
| Capacidade total | 120.034.122.752 bytes (~111,77 GiB) |
| GUID do volume (atual) | 27b24345-6346-4af5-99c2-1a60916597ea |
| GUID do volume (histórico) | 0a2a0bd7-a43f-4010-8908-4bfb0cafc5b5 (não corresponde mais) |
| Letra de unidade atual | Z: |
| Letras anteriores conhecidas | D: (antigo), Z: (atual) |
| Sistema de arquivos | NTFS (volume Z:) |
| Partições | 2 (reservada 16.759.808 bytes + principal Z: 120.016.863.232 bytes) |
| BitLocker | Desativado (FullyDecrypted, ProtectionStatus=Off, EncryptionMethod=None) |
| Saúde (Get-PhysicalDisk) | Healthy / OK |
| Temperatura | 31 °C (última leitura) |
| PowerOnHours | 3491 |
| Contadores de erro | 0 |

## 2. Estado do volume Z:

| Campo | Valor |
|-------|-------|
| DriveLetter | Z |
| FileSystem | (vazio — não acessível) |
| FileSystemLabel | (vazio) |
| Size | 0 |
| SizeRemaining | 0 |
| HealthStatus | Healthy |
| OperationalStatus | Unknown |
| Test-Path Z:\ | False (volume não montado/acessível) |
| Get-ChildItem Z:\ | 0 itens (inacessível) |

## 3. Eventos do Windows (últimos 7 dias)

### Corrupção detectada

| Data/Hora | Evento ID | Nível | Mensagem |
|-----------|-----------|-------|----------|
| 29/12/2026 16:05:30 | 130 | Aviso | A estrutura do sistema de arquivos no volume Z: foi reparada (online) |
| 29/12/2026 16:05:34 | 98 | Aviso | Volume Z: requer um Exame Online |
| 29/12/2026 16:05:34 | 55 | Erro | Corrupção detectada na estrutura do sistema de arquivos, no volume Z:. Natureza exata desconhecida. Requer verificação offline. |
| 29/12/2026 14:55:33 | 98 | Info | Volume Z: está íntegro. Nenhuma ação é necessária. |

### Instabilidade USB (histórico)

- 273 eventos "disk 51" + 10 "disk 153" em 9 dias, todos no Harddisk1 (SSD serial 116AC2101219).
- Re-enumeração de volume: HarddiskVolume19 → HarddiskVolume27 na janela do incidente.
- Desconexão em 26/12/2026 ~09:15–09:50 (mesma identidade após retorno).
- Desconexão em 29/12/2026 (volume Z: tornou-se inacessível após corrupção).

## 4. Causa provável das desconexões

**Causa provável: instabilidade do dispositivo ou barramento USB.**

Evidências:
1. Eventos disk 51/153 repetidos no Harddisk1 (SSD específico) — não ocorrem no disco interno.
2. Re-enumeração de volume (HarddiskVolume19 → HarddiskVolume27) indica queda e reconexão do dispositivo.
3. Volume Z: tornou-se inacessível (corrupção de sistema de arquivos) após evento de desconexão.
4. Adaptador USB genérico ("Mass Storage Device") — modelo de adaptador SATA-USB não identificado.
5. SMART não conclusivo por este bridge USB.

**Causa física (cabo, porta, hub, energia) não determinada** — exige inspeção pelo proprietário.

## 5. Estado lógico do dispositivo

- Volume Z: não montado/acessível (Test-Path False, Size 0).
- Sistema de arquivos: corrompido (evento 55) — requer verificação offline.
- Reparo online (evento 130) foi aplicado mas a corrupção persiste.
- Nenhum dado pôde ser lido da unidade.

## 6. BitLocker

- Estado: Desativado (FullyDecrypted, ProtectionStatus=Off, EncryptionMethod=None).
- Sem protetores configurados.
- Sem chave de recuperação (não aplicável — volume não criptografado).
- Recomendação: não alterar BitLocker antes de garantir acesso aos dados.

## 7. Ações realizadas (somente leitura)

1. `Get-Disk` — identificação de discos.
2. `Get-PhysicalDisk` — saúde e modelo.
3. `Get-Volume` — estado do volume.
4. `Get-Partition` — layout de partições.
5. `Get-BitLockerVolume` — estado da criptografia.
6. `Get-WinEvent` — eventos de disco/USB/corrupção.
7. `Test-Path Z:\` — acessibilidade do volume.
8. Busca por backups em C:\GasFlowBackups e C:\GasFlow-Backup-Staging.

Nenhuma operação de escrita foi executada no dispositivo original.

## 8. Recomendações

1. **Não executar CHKDSK /f ou /r** (regra de segurança — pode agravar a corrupção).
2. **Não formatar, inicializar ou reparticionar** o dispositivo.
3. Tentar recuperar dados via imagem setor a setor (se viável) em outro dispositivo saudável.
4. Se a recuperação falhar ou o dispositivo apresentar desconexões durante leitura, recomendar recuperação profissional.
5. Substituir cabo USB e testar em outra porta/alimentação antes de concluir falha física do SSD.
6. Considerar recuperação profissional se os dados forem importantes e a leitura direta falhar.

## 9. Bloqueios

- Volume Z: inacessível (corrupção de sistema de arquivos).
- Sem imagem setor a setor criada (dispositivo apresenta desconexões — risco de operação).
- Sem chave GPG ou BitLocker (dados em texto claro).
- Sem segunda cópia física independente (B1 aberto).

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## Revalidação complementar — 2026-12-31 (somente leitura)

- Disco 1 `Mass Storage Device`, serial `116AC2101219`, 120.034.122.752 bytes, GPT Healthy/Online; partição Z: 120.016.863.232 bytes (offset 16.777.216). Volume Z: sem FileSystem, `Size 0`, `SizeRemaining 0`, `OperationalStatus Unknown`, `Test-Path Z:\` = `False`, listagem inacessível.
- Eventos (últimos 30 dias): **310** `disk 51` em Harddisk1 (aumento de 273 no diagnóstico anterior; mais recente 28/12/2026 08:15:43), 1 `disk 11`; `Ntfs 55` em Z: 29/12/2026 16:05:34 (corrupção, exige verificação offline); `Ntfs 130` 29/12/2026 16:05:30; `Ntfs 98` de 31/12/2026 referem-se a outro volume (C:), não ao SSD externo.
- Conclusão: diagnóstico anterior **confirmado e agravado**; volume Z: continua inacessível. **Desconhecido:** integridade dos dados/backups no SSD e causa raiz. Nenhum reparo, formatação, `chkdsk`, escrita, restauração ou alteração de arquivo foi realizada. Recomenda-se recuperação profissional e teste de cabo/porta somente leitura.
- Detalhes em `docs/home-server/SSD-RECHECK-Z.md`.
