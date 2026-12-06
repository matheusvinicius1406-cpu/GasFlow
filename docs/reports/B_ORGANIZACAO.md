# Relatório B — Organização Arquitetural

## Inventário antes

A raiz do repositório misturava código, documentação e artefatos:

```
/  README.md, CHANGELOG.md, DEPLOY.md
   8 relatórios de marcos (.md) na raiz
   2 specs (.md) na raiz
   backend/ frontend/ desktop/ mobile/ whatsapp/ agent/ relay/
   docs/ (21 subpastas + arquivos soltos)
   deploy/, scripts/, monitoring/, e2e/
   10 docker-compose*.yml
```

Problemas: relatórios de sessão competindo com o README; specs sem pasta;
`docs/` com sobreposição (`ops` vs `operations`, `reports/audits` vs `audits`).

## Estrutura proposta

```
/                → apenas README, CHANGELOG, DEPLOY, licença
backend/         → código do núcleo (inalterado)
frontend/ desktop/ mobile/ whatsapp/ agent/ relay/  → clientes/serviços (inalterados)
deploy/ scripts/ monitoring/ e2e/                    → operação (inalterados)
docs/
├── README.md                 ← índice oficial (novo)
├── architecture/             ← 20 tópicos técnicos (novos)
├── functional/               ← módulos (novo)
├── business/                 ← comercial (novo)
├── manual/                   ← operador (novo)
├── marketing/                ← novo produto (novo)
├── reports/                  ← relatórios históricos + A–H (novo destino)
├── specs/                    ← specs de release/produto (novo)
├── audits/, security/, operations/, ...  → mantidos
```

## Estrutura final (após esta missão)

- Raiz com 3 markdown.
- `docs/reports/` com 8 relatórios históricos + 9 arquivos da missão.
- `docs/specs/` com 2 specs + índice.
- `docs/architecture/` com 20 documentos técnicos.
- `docs/functional/`, `docs/business/`, `docs/manual/`, `docs/marketing/`.
- `docs/README.md` como índice central.

## Arquivos movidos (git mv — histórico preservado)

| De | Para |
|---|---|
| `GASFLOW_PROGRESS.md` | `docs/reports/` |
| `GASFLOW_FINALIZATION_READINESS_2026-11-10.md` | `docs/reports/` |
| `M1_INTEGRATION_CLOSURE_REPORT.md` | `docs/reports/` |
| `M2_RUNTIME_ISOLATION_REPORT.md` | `docs/reports/` |
| `M2_2_RUNTIME_RECOVERY_REPORT.md` | `docs/reports/` |
| `D1_DRIVER_APP_MILESTONE_REPORT.md` | `docs/reports/` |
| `D1_1_DRIVER_AUTH_INTEGRATION_REPORT.md` | `docs/reports/` |
| `DRIVER_CLIENT_UPDATE_REPORT_2026-12-05.md` | `docs/reports/` |
| `release-v1.2.0-spec.md` | `docs/specs/` |
| `rastreio-entrega-inteligente-spec.md` | `docs/specs/` |

## Arquivos removidos

**Nenhum.** Não havia código morto comprovado nem arquivo cuja remoção fosse
segura sem execução de testes. A regra da missão (não deletar por aparência) foi
seguida.

## Referências atualizadas

- `README.md`: tabela de documentação agora aponta para `docs/README.md`,
  `docs/reports/` e `docs/specs/`.
- `docs/STATUS_E_PLANO.md`: caminho da spec de rastreio atualizado.

## O que **não** foi movido e por quê

- **Código dos componentes:** mover pastas quebraria imports, Dockerfiles,
  workflows e builds sem ganho comprovado.
- **`backend/app/presentation/api` vs `api/v1`:** fusão exige refatoração de
  rotas e testes — registrar como P2, não executar agora.
- **Composes:** consolidar exige validar cada variante em execução.
- **`docs/ops` vs `docs/operations`:** conteúdos distintos e históricos; unificar
  sem revisar cada arquivo criaria perda de contexto.

## Problemas corrigidos

1. Raiz poluída por relatórios → consolidada.
2. Specs sem lugar → `docs/specs/`.
3. Ausência de índice oficial → `docs/README.md`.
4. Documentação técnica inexistente como conjunto → criada.

## Testes executados nesta organização

- `git mv` preservou histórico (status mostra `R` renomeações).
- Checagem de referências por busca textual antes/depois.
- Verificação de links relativos dos novos documentos (ver
  [H_ESTADO_GIT.md](H_ESTADO_GIT.md)).

Suítes de código **não** foram executadas (ambiente sem dependências); como
nenhum arquivo de código foi alterado, o risco de regressão de software é nulo,
restando apenas risco documental.

## Dívidas remanescentes

| Item | Prioridade |
|---|---|
| Consolidar composes | P2 |
| Unificar `ops`/`operations` | P3 |
| Reduzir tamanho de arquivos de apresentação | P2 |
| Depreciar rotas legadas | P2 |
| Versionar fonte do desktop em vez de `dist` | P2 |
| Remover `debug.keystore` | P2 |
