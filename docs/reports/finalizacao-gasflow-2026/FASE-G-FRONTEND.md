# GASFLOW — FASE G: Frontend e design system

Data: 2026-12-13

## G.1 Stack (verificada)

React 19 + Vite + Tailwind v4 + TanStack Query + React Hook Form + Zod +
Recharts + Leaflet. Roteamento com React Router 7.

**Não houve migração de stack.** shadcn/ui com Base UI e Motion não foram
introduzidos: o projeto não os usa e a missão proíbe migração sem prova.

## G.2 Testes e build

| Verificação | Resultado |
|---|---|
| `npx vitest run` | 88 arquivos, **489 testes passam** |
| `npm run build` (`tsc -b && vite build`) | exit 0 (~90 s) |

O vitest reportou 3 avisos de ambiente (jsdom), sem teste falhando.

## G.3 Tokens — alinhamento com a identidade oficial

`src/index.css` foi ajustado para a paleta oficial:

| Token | Antes | Agora |
|---|---|---|
| `--background` (dark) | `#09090b` | `#101114` (Obsidian) |
| `--surface` | `#18181b` | `#24262b` (Grafite) |
| `--brand-primary` / `--primary` | `#f97316` | `#ff6b00` (Laranja Energia) |
| `--brand-secondary` | `#7c3aed` (roxo) | `#f5b52e` (Dourado Confiança) |
| `--primary-foreground` | `#09090b` | `#101114` (texto escuro sobre laranja) |
| `--foreground` | `#fafafa` | `#f4f4f4` (Branco) |

Fonte de títulos: `--font-display: 'Sora'`, aplicada a `h1..h4` e à classe
`.font-display`, com Inter no corpo. As duas famílias passaram a ser carregadas
em `index.html` (Google Fonts, `display=swap`, fallback `system-ui`).

O dourado não virou fundo dominante: ficou em `--brand-secondary`.

## G.4 O que NÃO foi verificado

- Aparência visual: **não vi a interface renderizada**. O build passa, mas
  contraste, espaçamento e legibilidade precisam de revisão no navegador.
- Responsividade, estados vazios, mensagens de erro e acessibilidade das telas
  não foram percorridos nesta janela.
- Bundle e re-renderizações não foram medidos.

## Estado da fase

| Item | Estado |
|---|---|
| Stack preservada | OK |
| 489 testes + build | TESTADO |
| Paleta oficial | IMPLEMENTADA (sem verificação visual) |
| Tipografia oficial | IMPLEMENTADA (sem verificação visual) |
| Revisão tela a tela | NÃO EXECUTADA |
