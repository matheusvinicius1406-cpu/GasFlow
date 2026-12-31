# ADR — Núcleo PIX em Rust (`gasflow-pay-core`)

**Status:** Aceito como unidade interna experimental (não integrada à produção;
Gate P fechado).
**Data:** 2026-12-31
**Contexto:** auditoria PIX revelou falhas de conformidade do BR Code e de
segurança no webhook/estado. A missão exige um núcleo de pagamentos próprio em
Rust, incremental, sem converter todo o backend, mantendo frontend React/TS e
Driver React Native.

## Decisão

1. Criar `services/gasflow-pay-core/` como primeira unidade Rust isolada,
   responsável por:
   - BR Code PIX (geração e validação TLV/CRC/limites/ASCII/TXID);
   - máquina de estados de pagamento com valores em centavos (`i64`, sem float);
   - webhook PIX assinado com anti-replay e validação de valor/moeda/recebedor/tenant;
   - API HTTP interna versionada `/internal/v1` com autenticação de serviço;
   - provider mock para testes (sem rede).
2. Expor o contrato interno apenas em loopback/rede privada, com
   `X-Internal-Token` em tempo constante e fail-closed; `PAY_CORE_ENABLED=false`
   por padrão no cliente Python.
3. Fixar dependências via `Cargo.lock` e compartilhar vetores BR Code entre
   Python e Rust (`contracts/pix-brcode-vectors.json`).
4. Não integrar o núcleo ao caminho de produção, não migrar tabelas e não
   expor à internet antes de aprovação do Gate P.

## Alternativas consideradas

| Alternativa | Motivo para não escolher agora |
|---|---|
| Manter somente Python | Falhas de BR Code/estado corrigidas no Python, mas núcleo próprio em Rust é requisito da missão e oferece validação independente |
| Reescrever todo o backend em Rust | Fora de escopo, risco alto, sem baseline/equipe; migração deve ser incremental |
| Integrar PSP real imediatamente | PSP/instituição não identificado, sem contrato/sandbox/custos; proibido por política |
| Usar biblioteca PIX de terceiro sem auditoria | Custo/licença/CVE desconhecidos; lógica pequena o suficiente para implementação auditável |

## Consequências

**Positivas:**
- Validação independente do BR Code (dois parsers, mesmos vetores).
- Base tipada e sem float para o domínio; transições explícitas.
- Contrato HTTP versionado permite evolução incremental.

**Negativas / riscos:**
- Duplicação temporária de lógica Python/Rust exige disciplina de contrato.
- Estado em memória no Rust não é durável; persistência/outbox/inbox precisam
  ser definidas antes de produção.
- Toolchain Rust não está instalado no host; builds/testes rodam em container
  `rust:1-slim-bookworm`. CI Rust e SCA (`cargo audit`/licenças) pendentes
  (`GFS-SEC-009`).
- Superfície adicional de serviço interno exige firewall/rede privada e rotação
  de token no deploy futuro.

## Critérios para promoção além de experimental

- Testes Rust + Python verdes no CI; `cargo audit`/SCA e licenças revisadas.
- Persistência durável e ownership único de tabelas definidos.
- Contrato com PSP homologado e Gate P aprovado (15 critérios).
- Benchmarks comparativos e observabilidade em homologação.

## Referências

- `docs/payments/PIX-ARCHITECTURE.md`
- `docs/payments/PIX-TEST-PLAN.md`
- `docs/payments/PIX-SECURITY-GATES.md`
- `docs/architecture/RUST-MIGRATION-ROADMAP.md`
