# ADR-0001 — Estratégia de Adoção do Rust

- **Status:** Aceito (decisão: não adotar agora)
- **Data:** 23/12/2026
- **Contexto:** Etapa 3 da missão de finalização/evolução do GasFlow
- **Decisores:** proprietário do GasFlow (responsável final); registro técnico
  produzido na auditoria

## Contexto

O GasFlow é composto por backend FastAPI (Python), frontend React/TypeScript,
Desktop Electron, app do entregador React Native, serviço WhatsApp Node.js,
Agent TypeScript e relay Python. A missão pediu avaliar onde Rust poderia
melhorar o produto sem reescrever a arquitetura principal.

Verificações em 23/12/2026:

- `rustc`, `cargo` e `go` não estão instalados na máquina de desenvolvimento.
- Não existe `Cargo.toml`, `Cargo.lock`, `.rs` ou `src-tauri/` no repositório.
- Nenhum gargalo de CPU/memória/latência foi medido nos componentes atuais.
- O Desktop Electron builda, testa (200/200 na Fase H) e tem auto-update.
- Roteirização/mapas possuem alternativas maduras (OR-Tools, OSRM, VROOM) que
  podem entrar como serviço Docker sem reescrever o backend.

## Decisão

**Não adotar Rust agora, nem parcialmente.** Manter a stack atual.

Candidatos futuros (Desktop Tauri 2, agente nativo de rede/LAN, operações de
baixo nível de impressora) ficam registrados, mas somente poderão avançar se:

1. houver problema concreto medido (RAM, tempo de abertura, tamanho,
   confiabilidade ou custo de operação);
2. o proprietário autorizar a instalação do toolchain e a PoC;
3. a PoC atingir critério objetivo comparado ao baseline (ex.: redução ≥ 30 %
   de RAM no Desktop ou ≥ 50 % de memória/CPU no agente, sem perder
   funcionalidades críticas).

## Alternativas consideradas

- **Manter stack atual** — escolhida.
- **Tauri 2 (Rust)** — sem medição do Electron; custo de nova stack/CI.
- **Go** — não instalado; criaria segunda stack nativa sem necessidade medida.
- **Kotlin** — só faria sentido em Android nativo; o app é React Native.
- **C/C++ existente (OR-Tools/OSRM/VROOM)** — usar como serviço quando o
  roteirizador próprio for aprovado; não é migração do backend.

## Consequências

- Positivas: nenhum risco de reescrita, zero custo de migração, foco nas
  pendências reais (dados comerciais, homologação, deploy, n8n e IA).
- Negativas: o Desktop continua em Electron (mais pesado que Tauri) e o
  agente de rede continua em script/Python.
- Mitigação: reavaliar com medição real caso haja reclamação de desempenho.

## Referências

- `docs/architecture/RUST_STRATEGY.md`
- `docs/architecture/GASFLOW_RUST_ROADMAP.md`
- `docs/reports/finalizacao-gasflow-2026/FASE-H-DESKTOP.md`
