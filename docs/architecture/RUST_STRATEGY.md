# GASFLOW — Estratégia de Adoção do Rust

**Data:** 23/12/2026
**Base:** auditoria de repositório, ambiente e documentação existente
(`docs/architecture/GASFLOW_RUST_ROADMAP.md`, `docs/reports/finalizacao-gasflow-2026/FASE-H-DESKTOP.md`).
**Estado deste documento:** avaliação concluída; nenhuma migração ou
dependência Rust aplicada.

---

## 1. Objetivo

Avaliar onde Rust poderia melhorar o GasFlow de forma **mensurável**, sem
reescrever a arquitetura atual (FastAPI, PostgreSQL, React, React Native,
Electron). A regra é: Rust só entra onde existe um gargalo real comprovado por
medição.

---

## 2. Estado atual verificado (23/12/2026)

| Verificação | Resultado |
|---|---|
| `rustc --version` / `cargo --version` | **Não instalados** (`command not found`) |
| `go version` | **Não instalado** (`command not found`) |
| `Cargo.toml`, `Cargo.lock`, arquivos `.rs`, `src-tauri/` no repositório | **Nenhum** |
| Backend | Python 3.12+ / FastAPI / SQLAlchemy |
| Frontend | React 19 + Vite + TypeScript |
| Desktop | Electron 44 + electron-builder 26 + TypeScript (`desktop/`) |
| App do entregador | React Native 0.76 (`mobile/`) |
| Agent | TypeScript/Node (`agent/`) |
| WhatsApp | Node.js + Baileys (`whatsapp/`) |
| Relay | Python (`relay/`) — fora do compose de produção |
| Impressão | Fila/spool no backend Python (`backend/app/application/printing/`), agente impressora via credencial `printer.agent` no Desktop |

Nenhum componente atual tem perfil de CPU/memória ou gargalo medido que
justifique reescrita nativa.

---

## 3. Candidatos avaliados

| Candidato | Problema concreto candidato | Situação atual | Métrica necessária | Rust hoje? |
|---|---|---|---|---|
| Desktop em Tauri 2 | Electron consome mais RAM e gera binário maior | Electron 44 funcional; build/testes verdes (Fase H, 200/200) | RAM em repouso e em operação, tempo de abertura, tamanho do instalador, tempo de auto-update, acesso a impressora/arquivos/IPC | **Não adotar agora** — sem medição do Electron, sem toolchain, auto-update já resolvido |
| Agente de rede / descoberta LAN | Descoberta mDNS/DNS e monitoramento do Home Server | Scripts PowerShell/Bash e Docker healthchecks já cobrem a operação | Consumo de memória/CPU e latência de detecção vs. script atual | **Não adotar agora** — não há dor medida |
| Operações de baixo nível (impressora/USB/RAW) | Envio ESC/POS direto à impressora | Já existe agente de impressão via backend/fila | Latência, taxa de falha, complexidade de distribuição/assinatura | **Não adotar agora** — sem prova de gargalo |
| Processamento pesado (otimização de rotas) | Matriz de distâncias/roteirização | OR-Tools (Python) e OSRM (C++, BSD) planejados; VROOM (C++) como alternativa | Tempo de resolução por rota, CPU, memória | **Não** — há soluções maduras em C++/Python; Rust não é necessário |
| Serviço de alto volume (relay/túnel) | Encaminhamento de tráfego | Relay em Python, fora do compose de produção | Vazão, latência, memória | **Não adotar agora** — sem medição |

---

## 4. Comparação com alternativas

| Alternativa | Vantagens | Desvantagens no GasFlow |
|---|---|---|
| **Manter a stack atual** (Python/TS/Node/Electron) | Zero custo de migração; equipe e CI já dominam; testes existem | Electron mais pesado que Tauri; script de rede menos robusto que binário nativo |
| **Rust (Tauri / binário nativo)** | Binário pequeno, baixo consumo, segurança de memória | Toolchain não instalado; nova linguagem/CI/distribuição/assinatura; reescrita e manutenção sem prova de ganho |
| **Go** | Compilação simples, bom para binário de rede | Também não instalado; criaria segunda stack nativa; sem necessidade medida para agente de rede |
| **Kotlin** | Útil apenas em Android nativo | O app do entregador é React Native; migrar traria reescrita sem benefício comprovado |
| **C/C++ (ex.: OSRM/VROOM)** | Já usados e maduros para roteirização | Não é reescrita; entra como serviço externo (Docker) quando aprovado |

---

## 5. Critérios e plano de prova de conceito (quando houver justificativa)

Só iniciar PoC após decisão explícita do proprietário e instalação autorizada
do toolchain (mudança de ambiente). Para qualquer candidato:

1. **Problema concreto:** descrever o gargalo observado (ex.: RAM do Desktop em
   uso real).
2. **Métricas:** RAM em repouso/operação, CPU, tempo de abertura, tamanho do
   instalador, taxa de erro, latência, consumo de disco.
3. **Baseline:** medir a implementação atual na mesma máquina e carga.
4. **Protótipo Rust:** mínimo, com as mesmas funções críticas (IPC, rede,
   impressora, auto-update, arquivos).
5. **Interoperabilidade:** conversa com FastAPI, WebSocket, impressora,
   arquivos e credenciais.
6. **Distribuição/atualização:** assinatura, auto-update, instalação limpa.
7. **Segurança:** permissões, segredos, superfície de ataque.
8. **Custo de manutenção:** build no CI, tamanho da equipe, dependências.

### Metas de aceitação sugeridas (a confirmar com medição real)

- Redução ≥ 30 % de RAM em repouso no Desktop **e** ganho equivalente em
  tempo de abertura/tamanho, sem perder auto-update nem impressão.
- Para agente nativo: redução ≥ 50 % de memória/CPU com mesma confiabilidade
  e distribuição simples.

Sem atingir critério objetivo, a decisão é **não migrar**.

---

## 6. Decisão

**DECISÃO: NÃO ADOTAR Rust neste momento (nem parcialmente).**

Motivos objetivos:

1. Toolchain Rust/Go ausente no ambiente (verificado em 23/12/2026).
2. Nenhum gargalo de desempenho medido no GasFlow atual.
3. O Desktop Electron está funcional, com build, testes e auto-update.
4. Roteirização e mapas têm alternativas maduras (OR-Tools/OSRM/VROOM) que
   entram como serviço, sem reescrever o backend.
5. Migrar por preferência tecnológica violaria a regra da missão.

**Condição para reabrir:** surgimento de problema medido (ex.: RAM do Desktop
em uso real, custo de distribuição ou falha do agente de impressão) **e**
autorização do proprietário para instalar o toolchain e executar a PoC.

Registro formal: `docs/architecture/adr/ADR-0001-estrategia-rust.md`.

---

## 7. Estado

| Item | Estado |
|---|---|
| Avaliação de candidatos | **CONCLUÍDA** |
| Documento de estratégia | **PRODUZIDO** |
| ADR | **PRODUZIDO** |
| PoC | **NÃO INICIADA** (sem justificativa medida; bloqueada por toolchain/decisão) |
| Código Rust no repositório | **NENHUM** |
| Decisão | **NÃO ADOTAR AGORA** |

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## Atualização 2026-12-31 — primeira unidade Rust

Criada `services/gasflow-pay-core/` (PIX: BR Code/validador, domínio/estado, webhook, API `internal/v1`) com `Cargo.lock`; ver `docs/architecture/ADR-PIX-RUST-CORE.md` e `docs/architecture/RUST-MIGRATION-ROADMAP.md`. Unidade experimental, cliente Python desligado, sem produção.
