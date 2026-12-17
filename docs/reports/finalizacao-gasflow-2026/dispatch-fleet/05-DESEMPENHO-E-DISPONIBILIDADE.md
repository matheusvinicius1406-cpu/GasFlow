# 05 — Desempenho e Disponibilidade

## Aba Desempenho (`PerformanceTab`)

Consome `GET /delivery/dispatch/performance?days=14` (janela padrão de 14 dias; backend limita 1..90 e fuso `America/Sao_Paulo`).

### Indicadores

- **Entregues em 14 dias** vs. total da semana anterior e variação percentual com base real (ou “sem base” quando não há base).
- **Taxa de sucesso** (% entregas concluídas / tentadas) e **entregas no prazo** (concluídas dentro da agenda) comparadas à semana anterior.
- **Atraso médio** em minutos; `null` exibido como “—”, nunca como zero.
- **Volume diário**: gráfico de barras com Recharts comparando, para cada dia, entregas do dia com o mesmo dia da semana da semana anterior (barra laranja = dia; barra cinza = mesmo dia da semana anterior).

### Comparação por dia selecionado

- Botões de dia (alvo mínimo 44px, rolagem horizontal contida) com dia da semana, data e entregues; dia parcial (hoje) sinalizado.
- O dia selecionado abre painel “dia selecionado vs. mesmo dia da semana anterior” com data anterior correspondente, entregues, falhas, entregues com atraso, taxa de sucesso, no prazo, atraso médio e tempo médio de entrega.
- Hoje é comparado com a mesma data da semana anterior; seção dedicada “Hoje vs. mesma data da semana anterior”.
- Sem nenhuma atividade no período, o gráfico cede lugar a estado vazio; não há zeros de demonstração.

### Disponibilidade da equipe

- Cartões Ativos / Disponíveis / Em rota / Pausados / Offline derivados do retrato atual no momento da consulta.
- A API declara `snapshot: "current"` e a UI informa a nota de que o sistema ainda não registra turnos históricos; o desempenho operacional usa entregas reais, não disponibilidade inventada.

### Desempenho por entregador

Tabela rolável (sem overflow da página em 360/390px) com entregador, status, entregues, falhas, no prazo, atraso médio e tempo médio; entregadores sem atividade no período não são preenchidos com números falsos.

### Contadores com escopo e janela de dados

- `build_dispatch_board`/`build_performance`: `delivered_today` e `failed_today` são filtrados pelo escopo do usuário (`driver_scope`) sem consulta duplicada; a consulta de `records` é limitada por `and_`/`or_` aos status ativos e a `DELIVERED`/`FAILED` dentro da janela de datas.
- DRIVER vê apenas as próprias entregas/falhas/alertas; totais e falhas de colegas não são expostos (teste de homologação dedicado).
- O teste sintético de desempenho (mesmo dia da semana) valida totais globais por delta sobre a linha de base e limpa/considera os dados compartilhados do SQLite da suíte, sem fragilidade de ordem de execução.

## Permissões e estados

- 403 na rota de desempenho (ex.: DRIVER) exibe `PermissionDenied` (“Sem permissão”), sem gráfico vazio enganoso.
- Carregamento com spinner; erro com `ErrorState` e botão de recarregar; sem dados com `EmptyState`.
- Alertas de conexão: offline e dados com mais de 2 minutos (stale) exibidos no topo da página.
