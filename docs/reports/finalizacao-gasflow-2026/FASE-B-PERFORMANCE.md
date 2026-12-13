# GASFLOW — FASE B: Diagnóstico de performance e estabilidade

Data: 2026-12-13
Evidências: `evidence/host-perf-20261213.txt`, `evidence/homeserver-perf-20261213.txt`

## B.1 Medições do host (Windows)

| Métrica | Valor observado |
|---|---|
| RAM livre | 3,56–3,62 GB de 11,82 GB |
| CPU (média instantânea) | 55% durante a suíte de testes |
| Maiores consumidores | `vmmemWSL` 1337 MB, `Memory Compression` 979 MB, `brave` 563 MB, `freebuff` 405 MB, `python` 357 MB, `Code` 299 MB, `MsMpEng` 227 MB |

`MsMpEng` (Defender) aparece na lista normal — não foi desativado, conforme a regra.

## B.2 Medições do Home Server (WSL `GasFlow-HS`)

| Container | CPU % | Memória / limite |
|---|---|---|
| backend | 0,14% | 191,1 / 768 MiB |
| whatsapp | 0,43% | 153,2 / 1024 MiB |
| grafana | 0,14% | 117,4 / 192 MiB |
| postgres | 0,01% | 51,75 / 640 MiB |
| prometheus | 0,01% | 47,39 / 384 MiB |
| alertmanager | 0,13% | 14,23 / 96 MiB |
| caddy | 0,00% | 12,04 / 96 MiB |
| redis | 0,48% | 9,141 / 128 MiB |
| frontend | 0,00% | 6,527 / 128 MiB |
| node-exporter | 0,00% | 8,914 MiB |
| postgres-exporter | 0,00% | 8,223 MiB |

Memória WSL: 5926 MB total, 1137 MB usados, 4789 MB disponíveis.
Disco: `/dev/sdd` 1007G, 21G usados (3%).
Swap: 20 MB de 2048 MB — sem pressão de memória.

**Conclusão:** o Home Server é leve (≈620 MB de containers). O consumo do host
vem do navegador, do VS Code e do WSL — não do GasFlow.

## B.3 Carga dos testes

A execução da suíte do backend sobe CPU para ~55% e RAM livre para ~3,6 GB.
Isso confirma a regra da missão: **um build/teste pesado por vez**.

Foi rodado com `-m "not slow"` porque o teste de escala (10k contatos) está
marcado `slow` e leva ~2,5 min sozinho; na primeira tentativa ele estourou o
limite de 120 s e derrubou o processo do pytest.

## B.4 Ações de alívio aplicadas nesta missão

- Nenhum serviço essencial foi parado.
- Nenhum container foi reiniciado.
- A suíte do backend rodou em segundo plano, uma única vez.
- O OneDrive foi religado na sessão anterior e permanece ativo.

## B.5 Riscos identificados

1. Build Android neste PC leva ~50 min com cache quente. Gerar APK sem
   necessidade consome a máquina inteira.
2. A suíte completa (3035 testes) consome ~20 min. Rodar em lotes por domínio
   é melhor que rodar tudo a cada alteração.
3. `vmmemWSL` cresce com uso do Docker/WSL; não foi reiniciado por regra.

## Estado da fase

**MEDIDA**. Nenhuma otimização destrutiva foi necessária. O gargalo é o
hardware (i3-10110U, 12 GB), não o GasFlow.
