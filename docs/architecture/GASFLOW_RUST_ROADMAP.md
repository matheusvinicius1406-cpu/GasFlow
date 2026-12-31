# GASFLOW — Roadmap Rust (estado real em 21/12/2026)

## Estado atual

- `rustc`, `cargo` e `go`: **não instalados** na máquina de desenvolvimento (verificado em 21/12/2026).
- Não existem `Cargo.toml`, arquivos `.rs`, `Cargo.lock` ou diretório `src-tauri` no repositório.
- Nenhuma POC Rust/Tauri foi executada. O backend permanece 100% Python/FastAPI.

## Fase A — Planejamento (revisão documental)

Candidatos com benefício técnico potencial (não decididos):

| Candidato | Motivo potencial | Pré-requisito |
|---|---|---|
| Desktop Tauri futuro | Menor RAM/CPU que Electron, executável menor | POC comparativa com Electron sob mesma carga |
| Agente de rede/descoberta local | Serviço de baixo consumo e descoberta mDNS/DNS | Necessidade real medida |
| Componentes de baixo nível (periféricos/impressora) | Acesso direto a USB/RAW | POC de driver/impressora |

Não candidatos: backend FastAPI (não reescrever), regras de negócio, IA.

## Fase B — POC (bloqueada por dependência externa)

Bloqueio: instalação do toolchain Rust/Tauri 2 exige decisão do dono (mudança no ambiente). Não foi instalado nada nesta missão.

Quando houver toolchain, a POC deve medir com a mesma carga do Electron:
inicialização, RAM, CPU, tamanho do executável, comunicação com FastAPI, IPC,
rede, impressora, USB, descoberta, segurança e atualização.

## Fase C — Decisão

Somente após medições reais. Go só entra na comparação se existir agente independente real; evitar Rust e Go para a mesma responsabilidade. Sem autorização e sem POC, nenhuma migração será iniciada.

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## Atualização 2026-12-31 — primeira unidade Rust

Marco inicial: `services/gasflow-pay-core/` (PIX interno experimental, 8 testes Rust em container, benchmark baseline). Planejamento detalhado em `docs/architecture/RUST-MIGRATION-ROADMAP.md`; decisão em `docs/architecture/ADR-PIX-RUST-CORE.md`. Nada promovido a produção.
