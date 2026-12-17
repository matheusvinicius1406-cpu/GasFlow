# 18 — Desenvolvimento Seguro e Privacy by Design

**Data:** 2026-12-17

## 1. Princípios obrigatórios no projeto

1. **Minimização:** coletar só o necessário para a finalidade. Não adicionar
   campo pessoal sem justificativa e base legal no ROPA.
2. **Finalidade:** cada novo tratamento entra no ROPA e na matriz de bases
   legais antes de ir para produção.
3. **Privacy by Default:** padrão fechado (ex.: provedores de IA desligados;
   campanhas exigem flag; `WA_BROADCAST_ENABLED=false`; docs/metrics fechados
   em produção).
4. **Isolamento por tenant:** toda tabela de negócio tem `tenant_id` e filtro
   em toda consulta; teste de isolamento obrigatório.
5. **Consentimento não é padrão:** usar execução de contrato/obrigação
   legal/legítimo interesse quando cabível. Quando usar consentimento, ele
   precisa ser livre, informado, específico, destacado, revogável e com prova.
6. **Separação de consentimentos:** aceite de termos ≠ ciência de aviso de
   privacidade ≠ consentimento de marketing ≠ cookies opcionais ≠ autorização
   de rastreamento.
7. **Sem PII em log:** usar `RedactingFilter`; não logar payload, senha, token,
   documento, foto ou conversa completa. Revisar `extra` de logs novos.
8. **Segredos:** nunca no código, no frontend, no renderer, no log ou em build.
   Só env/arquivo de segredo/cofre local.
9. **Dados de teste:** nunca usar cópia de produção em teste/E2E; usar dados
   sintéticos ou anonimizados.
10. **Migrations:** nunca editar migration aplicada; testar em banco isolado;
    backup antes; reversível; uma única head (`alembic heads`).
11. **Novos endpoints:** exigem auth/RBAC/tenant, validação Pydantic, rate
    limit quando público, e teste negativo (sem auth, outro tenant, outro
    papel).
12. **Novos fornecedores/terceiros:** passar pelo checklist
    `internal/procedimentos/novo-fornecedor.md` e atualizar `13`/`14`.
13. **Mudança de texto legal:** bumpar versão do aviso/consentimento e registrar
    a decisão (ex.: `PRIVACY_NOTICE_VERSION` em `public_signup.py`).
14. **Revisão humana:** decisões jurídicas e exclusões definitivas passam por
    advogado/responsável; nenhuma IA decide sozinha sobre dados pessoais.

## 2. Checklist de PR (revisão)

- [ ] A mudança coleta ou expõe dado pessoal novo? Atualizou inventário/ROPA?
- [ ] A base legal e a finalidade estão claras?
- [ ] Respeita tenant e permissão? Tem teste negativo?
- [ ] Há log de PII/segredo? Sanitizado?
- [ ] Migração reversível + backup + uma head?
- [ ] Testes de privacidade/cookies/consentimento quando aplicável?
- [ ] Nenhuma chave/segredo em diff?
- [ ] Documentação em `docs/compliance` atualizada?

## 3. Testes obrigatórios por tipo de mudança

| Mudança | Testes mínimos |
|---|---|
| Endpoint/rota | auth, RBAC, cross-tenant, validação de entrada (`test_auth_negative_matrix`, `test_cross_tenant_isolation`) |
| Banco/migration | `test_migrations_schema_alignment`, `test_init_db_alembic_boot`, migration em SQLite temporário |
| LGPD | `test_lgpd` (export/erase/auditoria/idempotência) |
| Rastreamento | `test_driver_location_ingest`, `test_driver_location_history`, `test_public_tracking` |
| Cookies/armazenamento | testes de UI/formulário correspondentes |
| Mobile consentimento | `mobile/tests/session.test.ts` |
| Cadastro público | `backend/tests/test_public_signup.py` + frontend `InviteSignupPage.test.tsx` |

## 4. Dependências e supply chain

- Trivy no CI + `.trivyignore`; pre-commit configurado.
- Revisar dependências novas (licença, manutenção, telemetria embutida).
- Recomendado adicionar Semgrep/Bandit (S6).

## 5. Resposta a incidente de desenvolvimento

Se um segredo for commitado: **revogar primeiro**, depois remover do histórico
autorizado. Não apenas "apagar do último commit".
