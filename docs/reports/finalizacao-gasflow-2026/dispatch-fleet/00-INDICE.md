# Central de Despacho (Fleet) — GasFlow — Índice da Entrega

**Data:** 16/12/2026
**Repositório:** `C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow`
**Branch de trabalho:** `main` @ `37ea792` (já estava 4 commits à frente de `origin/main`; nenhum commit/push/merge foi feito nesta entrega).

## Resumo executivo

A Central de Despacho foi integrada ao GasFlow reutilizando o que já existia no produto:

- backend FastAPI/SQLAlchemy com persistência real de entregas, motoristas, veículos, estoque e auditoria;
- mapa Leaflet/OpenStreetMap já usado em `DriverMap` (sem trocar por MapLibre);
- roteirização/OSRM e OR-Tools opcional já presentes, sem novos serviços pagos;
- frontend React/Vite/TanStack Query/Recharts e biblioteca de UI interna.

Nenhuma posição de GPS, peso, capacidade, ETA ou dado de demonstração foi inventado. Valores ausentes permanecem `null`/“—”. Peso (kg) não existe no schema; a capacidade é exibida somente em unidades reais por produto.

## Percentuais (baseados em evidência)

| Dimensão | Percentual | Base |
|---|---:|---|
| Implementação do escopo viável da Central de Despacho | **92%** | Código backend + frontend completo; lacunas documentadas (peso em kg e turnos históricos não existem no modelo de dados; mapa reaproveita Leaflet em vez de MapLibre) |
| Integração | **85%** | Stack real Docker Compose (nginx + FastAPI/Alembic + PostgreSQL 16 + Redis + React) com migration aplicada e E2E Chromium 2/2; sem clone de produção e sem merge dos branches Fleet/mobile |
| Homologação automatizada | **85%** | Backend focado 34 testes passed (8 dispatch + 9 homologação + 17 realtime; concorrência/rollback/eventos/permissões), migration 38/38 em SQLite isolado + PostgreSQL E2E, frontend 92 arquivos/549 testes, `tsc -b` limpo, `vite build` OK, E2E navegador real 2/2; suíte backend completa com 13 falhas pré-existentes/ambientais fora do escopo |
| Homologação manual | **10%** | Nenhuma validação humana em dispositivo físico/360-390px/leitor de tela/GPS real; somente Chromium headless desktop automatizado |

Detalhamento por área em `09-PENDENCIAS-E-PORCENTAGENS.md` e evidências completas em `08-TESTES-E-EVIDENCIAS.md`.

## Documentos

| # | Arquivo | Conteúdo |
|---:|---|---|
| 00 | `00-INDICE.md` | Este índice, resumo e percentuais |
| 01 | `01-ARQUITETURA-E-INTEGRACAO.md` | Endpoints, camadas, persistência, auditoria, eventos e migração |
| 02 | `02-DESPACHO-E-MAPA.md` | Mapa 2D ao vivo, filtros, seguir entregador, próxima parada, consistência lista/mapa |
| 03 | `03-VIAGENS-E-EDICAO.md` | Viagens, paradas ordenadas, atraso, prioridade, observação, conflitos de versão |
| 04 | `04-CAPACIDADE-ESTOQUE-REATRIBUICAO.md` | Capacidade por entregador/veículo, estoque, bloqueios, atribuição/reatribuição transacional |
| 05 | `05-DESEMPENHO-E-DISPONIBILIDADE.md` | 14 dias, comparação com mesmo dia da semana anterior, volumetria, atrasos, equipe |
| 06 | `06-TEMPO-REAL-E-SEGURANCA.md` | Tempo real, invalidação de caches, papéis/permissões, estados offline/stale |
| 07 | `07-LICENCAS-OPEN-SOURCE.md` | Política de licenças e justificativa de reuso |
| 08 | `08-TESTES-E-EVIDENCIAS.md` | Comandos e resultados exatos executados |
| 09 | `09-PENDENCIAS-E-PORCENTAGENS.md` | Lacunas, riscos, matriz de percentuais e próximos passos sob autorização |

## Preservação de branches e arquivos

- Branch de referência Fleet `origin/freebuff/e5230337b778a35c8f9fb716` @ `8301685228368439c0b98b9c915c9eb1faa71730`: consultada, **não mergeada**.
- Branch mobile `origin/freebuff/4a3c215075575f74de1c4c68` @ `b30b6f91cb4b9a05613e7e8e83e4cba6aa15cbce`: **preservada, não mergeada**.
- Arquivo pré-existente não rastreado `docs/reports/gasflow-host-android-2026-12-11/exec-20261214-1616/lab-offline-after-sync.txt`: **não tocado**.
- Alterações entregues **não commitadas**, aguardando autorização explícita.
