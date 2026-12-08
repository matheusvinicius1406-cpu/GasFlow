# Testes e Homologação

## Pirâmide praticada no repositório

| Nível | Ferramenta | Onde | Volume observado |
|---|---|---|---|
| Unidade/integração backend | pytest | `backend/tests` | 165 arquivos; ~2.310 testes citados em 2026-10-20 |
| Frontend | Vitest + Testing Library | `frontend/src/**/*.test.tsx` | ~528 testes citados |
| WhatsApp | node:test | `whatsapp/tests` | ~106 testes citados |
| Desktop | node:test | `desktop/tests` | ~152 testes citados |
| Mobile | node:test (lógica pura) | `mobile/tests` | vários módulos de `logic/` |
| Relay | pytest | `relay/tests` | 1 arquivo |
| E2E | Playwright | `e2e/tests` | 9 specs: auth, customers, orders, products, drivers, pix, financeiro, whatsapp |
| Integridade | scripts próprios | `tests/integrity_audit.py` + allowlist | gate de integridade |
| Segurança de dependências | Trivy | CI | `.trivyignore` |

Cobertura declarada no README: **57%** (badge).

## Comandos

```bash
cd backend  && python -m pytest -q
cd frontend && npm test
cd whatsapp && npm test
cd desktop  && npm test
cd mobile   && npm test
cd e2e && npx playwright test          # requer stack Docker
```

## Gates de qualidade

```bash
python -m ruff check . ; python -m ruff format --check .
cd backend && python -m mypy app/
```

`docs/STATUS_E_PLANO.md` registra ruff/mypy strict em 0 erros e vulture 0 no
baseline de outubro.

## Padrões de teste observados

- Fakes de repositório em vez de banco real na maioria dos testes de caso de uso.
- Testes de contrato do app do entregador (`test_delivery_readiness_mobile_contracts.py`).
- Testes negativos de auth (`test_auth_negative_matrix.py`).
- Concorrência de caixa (`test_cash_concurrency*`, inclusive Postgres).
- Isolamento de tenant (`test_cross_tenant_isolation.py`).
- Integridade de rotas (`test_app_integrity.py`).

## O que esta missão executou

Esta missão **não** instalou dependências nem executou as suítes: o ambiente é
um contêiner sem `node_modules`, sem venv e sem Docker. A verificação feita foi
estrutural (existência dos arquivos/CI) e de integridade dos links da nova
documentação. Ver [Relatório H](../reports/H_ESTADO_GIT.md) para o estado
exato.

## Recomendações

1. Rodar `pytest` + `vitest` antes de qualquer commit estrutural.
2. Adicionar teste de contrato para cada novo endpoint (o módulo Marketing traz
   muitos).
3. Criar testes de provider mockado para Meta/Google Ads, como já se faz com IA.
4. Medir cobertura por módulo, não só global.
