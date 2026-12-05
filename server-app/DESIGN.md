# GASFLOW SERVER — Sistema visual

Documento de decisão do **GasFlow Server** (aplicativo Electron de administração
do Home Server). Não é o `DESIGN.md` do frontend comercial: aqui a interface é
somente leitura, orientada a operação, e cada número precisa ter origem
identificável.

## 1. Princípios

1. **Dado real ou ausência explícita.** Todo indicador vem de uma rota que
   respondeu. Sem resposta, a tela mostra `—`, `Sem leitura`, `Não disponível`
   ou o motivo do erro. Nunca zero, nunca média estimada, nunca "exemplo".
2. **Hierarquia antes de decoração.** Estado geral → indicadores → detalhe.
   Uma única cor de destaque (âmbar) por tela; verde/vermelho/amarelo são
   reservados a estado semântico.
3. **Calma operacional.** O painel não comemora nem dramatiza. Uma falha de
   serviço aparece como falha do serviço, não como "servidor fora do ar".
4. **Densidade legível.** Informação compacta com respiro: 13 px de corpo,
   11 px para rótulos, alinhamento à esquerda e números tabulares.
5. **Somente leitura.** Nenhuma ação destrutiva, nenhum botão que finge operar
   o servidor. A interface descreve o ambiente; não o altera.

## 2. Camadas de referência

| Camada | O que foi aplicado |
|---|---|
| **Apple HIG** | Hierarquia por peso tipográfico; estados com rótulo textual além da cor; áreas de toque ≥ 28 px; foco de teclado sempre visível; movimento curto e funcional; nada de vidro em toda parte. |
| **Anti-slop** | Sem gradiente aleatório, glow, glassmorphism global, cards repetidos sem hierarquia, gráfico decorativo, ícone sem função ou texto de demonstração. |
| **Identidade GasFlow** | Base obsidiana quase preta, acento âmbar (#FF781F) com moderação, tipografia Segoe UI Variable/Cascadia, raio 10–14 px, hairlines em vez de sombras pesadas. |

DashboardCN e Dashral (MIT, shadcn/Radix/recharts) foram avaliados como
**referência de padrão**, não como código: dependem de Tailwind v4 e shadcn,
ausentes nesta aplicação. O que foi adotado — faixa de estado, tiles de KPI com
dica de origem, série temporal compacta, lista de serviços com ponto + rótulo —
foi reimplementado com tokens e SVG locais, sem novas dependências.

## 3. Tokens

Fonte única: `src/renderer/styles/tokens.css`. Componente não declara valor
literal quando existe token.

### Cor (tema escuro, único suportado)

| Papel | Token | Valor |
|---|---|---|
| Fundo | `--bg` | `#08090B` |
| Superfície | `--surface` | `#171A20` |
| Superfície elevada | `--surface-raised` | `#1D222A` |
| Borda | `--border` | `rgba(255,255,255,.075)` |
| Borda forte | `--border-strong` | `rgba(255,255,255,.14)` |
| Texto | `--text` | `#F5F6F8` |
| Texto secundário | `--text-muted` | `#9299A5` |
| Texto terciário | `--text-faint` | `#79818D` |
| Acento | `--accent` | `#FF781F` |
| Sucesso | `--success` | `#32D583` |
| Atenção | `--warning` | `#F5B942` |
| Falha | `--danger` | `#FF5263` |
| Informação | `--info` | `#69A9FF` |
| Desconhecido | `--unknown` | `#8A919C` |

Cada cor semântica tem variante `-soft` (fundo) e `-border`. Nunca usar a cor
pura como fundo de área grande.

### Tipografia

| Uso | Tamanho | Peso |
|---|---|---|
| Título de página | 30 px / 1.15 | 700 |
| Título de faixa de estado | 24 px / 1.2 | 700 |
| Título de seção / card | 15 px e 13 px | 600 |
| Corpo | 13 px / 1.55 | 400 |
| Metadado, dica | 12 px | 400 |
| Rótulo caixa-alta, eyebrow | 11 px, tracking .08em | 600 |
| Números e identificadores | `--font-mono`, 11–13 px, tabular | 500–600 |

`Segoe UI Variable Display` para títulos, `Text` para corpo, `Cascadia Mono`
para valores técnicos. Sem fonte externa, sem download em runtime.

### Espaço, raio, elevação, movimento

- Escala de 4 px: 4, 8, 12, 16, 20, 24, 32, 40, 48.
- Raio: 4 / 6 / 10 / 14 / 18 px; pílula para badges e chips.
- Elevação: `--shadow-sm` em repouso, `-md` só em superfície flutuante;
  preferir hairline (`--border`) a sombra.
- Movimento: 120/180/260 ms, `cubic-bezier(.2,.7,.3,1)`; respeitar
  `prefers-reduced-motion`.

## 4. Semântica de estado

Quatro estados e um vocabulário fixo:

| Estado | Cor | Rótulo | Uso |
|---|---|---|---|
| `healthy` | sucesso | Operacional | Respondeu e está pleno |
| `degraded` | atenção | Degradado / Atenção | Respondeu com pendência |
| `down` | falha | Fora do ar / Sem conexão | Falhou ou não respondeu |
| `unknown` | cinza | Desconhecido / Sem leitura | Não foi reportado |

Regras:

- Cor nunca é o único sinal: sempre há ponto + palavra.
- `unknown` não é promovido a `healthy` em agregações (`aggregateHealth`).
- "Servidor fora do ar" só quando o próprio backend não responde. Serviço
  dependente fora do ar com backend saudável → **Serviço em falha**.

## 5. Composição do Dashboard

1. **Faixa de estado** (`.hero`): um único veredito, a frase que o explica e
   três estatísticas — uptime, latência da readiness e estado de `/ready`.
   Rodapé declara a fonte: `GET /health · GET /ready`.
2. **KPI** (4 colunas): Backend, PostgreSQL, WhatsApp, Uptime. A dica sempre
   nomeia a origem (`checks.database · OK`, `HTTP 200 · resposta do liveness`).
3. **Serviços monitorados** × **Latência da sondagem**: lista real de serviços
   e série temporal da sessão.
4. **Visão consolidada**: só aparece com dados; quando o endpoint não existe,
   um único aviso substitui três cards vazios.

## 6. Gráficos

- Só com **duas ou mais medições reais**. Uma amostra é estado vazio, não um
  ponto inventado.
- Escala parte de zero. Escala mínima→máxima transforma ruído de milissegundos
  em queda dramática e falsa.
- Medições são da sessão atual, em memória; nada é persistido nem simulado.
- Sem eixo decorativo: título, resumo acessível (`aria-label`), horário da
  primeira e da última leitura e mín/média/máx em texto.
- Paleta de séries reservada em `--chart-series-*` para quando houver mais de
  uma série real.

## 7. Layout e navegação

- Sidebar fixa de 248 px com grupos (Visão geral, Operação, Sistema) e item
  ativo com barra âmbar + fundo suave.
- Topbar de 64 px com endereço, estado da conexão, horário e atualização.
- Conteúdo com largura máxima de 1520 px, `grid-4 → 2` em 1180 px e `grid-2 → 1`
  em 980 px. A janela mínima é 1024 × 680.
- Rolagem apenas na área de conteúdo; sidebar e topbar permanecem.

## 8. Componentes (fonte)

| Componente | Arquivo |
|---|---|
| Card, KPI, Badge, Banner, ProgressBar, Estados, Sparkline, Stat | `src/renderer/components/ui.tsx` |
| Lista de serviços | `src/renderer/components/ServiceStatusList.tsx` |
| Faixa de estado e composição do Dashboard | `src/renderer/pages/Dashboard.tsx` |
| Tokens | `src/renderer/styles/tokens.css` |
| Componentes e utilitários | `src/renderer/styles/components.css` |
| Layout global | `src/renderer/styles/layout.css` |

## 9. Não fazer

- Preencher CPU, memória, armazenamento, uptime ou backup sem fonte real.
- Colorir número sem significado de estado.
- Empilhar cards "Não disponível" quando um aviso resolve.
- Adicionar gráfico para preencher espaço.
- Expor token, senha, DSN ou mensagem crua de exceção na tela.
- Publicar o console administrativo pelo túnel público.
