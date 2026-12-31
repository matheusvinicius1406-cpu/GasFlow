# Roadmap de Migração Incremental para Rust — GasFlow

**Data:** 2026-12-31
**Escopo:** migração incremental, sem converter todo o backend de uma vez.
Frontend React/TS e Driver React Native permanecem como estão. Nenhuma etapa
autoriza deploy ou produção sem Gate R/P aplicáveis.

## Princípios

- Uma unidade de cada vez, com contrato versionado e testes de contrato.
- Um único escritor por conjunto de tabelas; evitar escrita dupla Python/Rust.
- Outbox/inbox transacional antes de mover fluxo financeiro.
- Baseline de performance **antes** de afirmar ganho (medir Python e Rust no
  mesmo cenário/hardware).
- Dependências fixadas (`Cargo.lock`), licenças e CVEs revisadas (`GFS-SEC-009`).
- API interna Rust nunca exposta à internet; autenticação de serviço obrigatória.
- Gates A/B/C/M/R/S/P permanecem fechados até decisão formal.

## Fases

| Fase | Unidade | Estado | Critério de saída |
|---|---|---|---|
| R0 | Auditoria e contenção PIX no Python | Feito localmente (sem commit) | Testes de regressão verdes; revisão do proprietário |
| R1 | `gasflow-pay-core`: BR Code + domínio + webhook + API interna (mock, memória) | Criado e testado em container | Testes verdes, vetores compartilhados, benchmark baseline, `Cargo.lock` |
| R2 | Persistência durável do núcleo (ownership de tabelas), inbox/outbox | Não iniciado | Migração aditiva testada em homologação; sem escrita dupla |
| R3 | CI Rust (build/test/clippy/fmt), `cargo audit`/SCA/licenças/SBOM | Não iniciado | Pipeline bloqueante verde; GFS-SEC-009 endereçado para Rust |
| R4 | Integração interna Python ↔ Rust atrás de flag (sem PSP real) | Cliente Python criado e desligado | Testes de contrato + observabilidade; nenhuma rota de produção afetada |
| R5 | Autoridade de valor e convergência `payments` ↔ financeiro FASE 8 | Não iniciado | Valor derivado do recebível; sem Float no caminho novo; backup/janela aprovados |
| R6 | Adapter PSP real homologado (sandbox) | Bloqueado | PSP identificado, custos aprovados, contrato oficial, testes sandbox |
| R7 | Produção controlada do PIX | Bloqueado | Gate P (15 critérios) + Gate R aprovados |

## Fora de escopo desta migração

- Reescrever frontend, mobile ou módulos não financeiros em Rust.
- Migrar dados de produção sem backup verificado/janela aprovada.
- Substituir pagamentos de produção antes de homologação.
- Wallet/saldo/transferência entre usuários; acesso direto a SPI/DICT.

## Riscos e mitigação

| Risco | Mitigação |
|---|---|
| Divergência Python/Rust | Vetores compartilhados + testes de contrato + versão `internal/v1` |
| Ganho de performance não comprovado | Benchmark equivalente no Python e Rust antes de afirmar ganho |
| Dependências vulneráveis | `Cargo.lock`, `cargo audit`, revisão de licenças no CI |
| Duplicidade de escrita | Ownership único de tabelas; outbox/inbox transacional |
| Exposição do serviço interno | Bind loopback/rede privada, token de serviço, firewall; nunca proxy público |
| Pressão para ligar PSP real | Gate P fechado; bloqueio explícito de credenciais/custos desconhecidos |
