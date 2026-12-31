# REVALIDAÇÃO DO SSD EXTERNO (Z:) — 2026-12-31

**Escopo:** revalidação **somente leitura** do SSD externo identificado em
2026-12-30, para comparar com o diagnóstico anterior. Nenhum comando de
reparo, formatação, reparticionamento, `chkdsk`, defrag, escrita ou restauração
foi executado. Nenhum backup foi restaurado ou copiado.

## 1. Estado observado nesta revalidação

| Campo | Observado em 2026-12-31 |
|---|---|
| Disco Windows | Disk 1 — `Mass Storage Device` |
| Serial USBSTOR | `116AC2101219` |
| Capacidade | 120.034.122.752 bytes (~111,77 GiB) |
| Layout | GPT, `Healthy` / `Online` |
| Partição 2 (Z:) | 120.016.863.232 bytes, offset 16.777.216 |
| Letra | `Z:` |
| Volume Z: FileSystem | vazio (sem sistema de arquivos reconhecido) |
| Volume Z: Size / SizeRemaining | 0 / 0 |
| HealthStatus / OperationalStatus | `Healthy` / `Unknown` |
| `Test-Path Z:\` | `False` |
| Listagem de `Z:\` | falha: "Não é possível localizar a unidade. Não existe uma unidade com o nome 'Z'." |

> `HealthStatus = Healthy` no nível do disco/partição **não** significa que o
> volume ou os dados estão saudáveis. O volume não monta e não é acessível.

## 2. Eventos do Windows (últimos 30 dias, somente leitura)

| Evento | Contagem / data | Interpretação |
|---|---|---|
| `disk 51` em `\Device\Harddisk1` | **310** eventos; mais recente 28/12/2026 08:15:43 (durante paginação) | Aumento em relação ao diagnóstico anterior (273); instabilidade persistente do dispositivo/cabo/controladora |
| `disk 11` em `\Device\Harddisk1` | 1 | Erro de controlador detectado |
| `Ntfs 55` em Z: | 29/12/2026 16:05:34 | Corrupção de estrutura de arquivos; exige verificação offline |
| `Ntfs 130` em Z: | 29/12/2026 16:05:30 | Estrutura reparada online antes da falha |
| `Ntfs 98` em Z: | 29/12/2026 16:05:34 | Volume Z: requer exame online |
| `Ntfs 98` em C:/outro volume | 31/12/2026 08:06–08:07 | Referem-se a outro volume; não ao SSD externo |

## 3. Comparação com o diagnóstico de 2026-12-30

| Aspecto | 2026-12-30 | 2026-12-31 | Mudança |
|---|---|---|---|
| Identificação (serial/capacidade/GPT) | Mesmo dispositivo | Mesmo dispositivo | Sem mudança |
| Acesso a `Z:\` | Inacessível | Inacessível | **Agravado/persistente** |
| `disk 51` Harddisk1 | 273 eventos | 310 eventos | **Aumentou (+37)** |
| Corrupção NTFS em Z: | `Ntfs 55/98/130` em 29/12 | Confirmada; exige verificação offline | Persistente |
| `disk 11` | 1 evento histórico | 1 evento | Sem mudança |
| Origem dos `Ntfs 98` recentes | Z: | 31/12 refere-se a outro volume | **Observado:** não confundir com Z: |

## 4. Conclusão

- O diagnóstico anterior é **confirmado e agravado** pela contagem crescente de
  `disk 51` no mesmo dispositivo. O SSD externo continua com o volume `Z:`
  inacessível e corrupção NTFS registrada.
- **Desconhecido:** se os dados em `Z:\GasFlowBackups` permanecem íntegros e
  recuperáveis; integridade física do SSD/cabo/adaptador; causa raiz exata.
- **Recomendação:** interromper tentativas de acesso/escrita, substituir
  cabo/porta para teste de bancada somente leitura e, se os dados forem
  importantes, buscar **recuperação profissional** antes de qualquer reparo.
- **Não** considerar o SSD saudável pelo fato de `Z:` aparecer na listagem de
  discos/volumes; não há evidência de mount/leitura bem-sucedida.
- Nenhum backup foi restaurado, movido, apagado ou alterado nesta revalidação.
