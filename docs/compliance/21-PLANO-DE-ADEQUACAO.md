# 21 — Plano de Adequação (Fases A–H)

**Data:** 2026-12-17
**Estado:** executado até onde depende só do repositório. Itens que dependem de
produção, identidade jurídica ou advogado estão marcados como pendentes.

## Fase A — Preservação e inventário — ✅ concluída (escopo local)
- [x] Estado do Git registrado sem commit/push (`internal/evidencias/00-estado-inicial-git.md`).
- [x] Estrutura mapeada (backend, frontend, mobile, desktop, whatsapp, agent, relay, deploy).
- [x] Bancos localizados e inspecionados em modo somente leitura.
- [x] Documentos existentes mapeados (não duplicados nem movidos).
- [x] Dados pessoais e fluxos inventariados (`02`, `03`, `05`).
- [ ] Confirmar inventário no Home Server/produção (sem acesso nesta sessão).

## Fase B — Separação e organização — 🟡 parcial
- [x] Convenção `gasflow_<ambiente>_<dominio>` documentada (`04`).
- [x] E2E renomeado para `gasflow_e2e_core`.
- [x] WhatsApp SQLite aceita `WA_DB_PATH` e nome canônico em instalação nova; legado preservado.
- [x] `.env.example` com nome canônico `gasflow_prod_core`.
- [x] `docs/compliance/` criado (21 + públicos + internos).
- [ ] Renomear `gasflow` de produção → exige janela + backup (plano em `04`, não executado).
- [ ] Separar roles Postgres app/migração (não executado; exige produção).
- [ ] Renomear SQLite Desktop/dev (não executado; risco de quebra).

## Fase C — Segurança técnica — 🟡 parcial (controles já existentes + correções)
- [x] Auditoria de auth/RBAC/tenant/logs/backup/comprovantes/rastreio/IA.
- [x] Documentada a matriz de acesso (`10`) e a política de segurança (`09`).
- [x] Corrigido consumo de consentimento no rastreamento (só inicia com aceite).
- [ ] MFA admin, tokens fora de `localStorage`, cleartext Android, GPG obrigatório, SAST — backlog (`09`, S1–S12).

## Fase D — Conformidade — 🟡 parcial
- [x] Bases legais propostas por finalidade (`06`), LIA (`16`), riscos/RIPD (`15`).
- [x] Cookies/armazenamento inventariados; sem cookie opcional → sem banner fictício (`08`).
- [x] Formulário público de cadastro ajustado (ciência do aviso + prova sem PII).
- [x] Retenção existente documentada e lacunas listadas (`07`).
- [x] Transferências internacionais mapeadas (`14`).
- [x] ECA Digital avaliado (`17`).
- [ ] Definições jurídicas (bases, prazos fiscais, mecanismo de transferência, controlador/operador).
- [ ] Prazos de retenção de logs/leads/IA/auditoria implementados.

## Fase E — Documentos — 🟡 parcial
- [x] Política de Privacidade, Cookies, Termos e avisos em rascunho (`public/`).
- [x] Políticas internas, procedimentos e modelos (`internal/`).
- [ ] Preencher identidade/contatos/encarregado — depende do responsável.
- [ ] Revisão jurídica e aprovação.

## Fase F — Implementação — 🟡 parcial
- [x] Mobile: decisão livre de GPS (aceitar/recusar), texto corrigido, rastreamento condicionado, perfil mostra recusa.
- [x] Frontend: texto do cadastro público ajustado.
- [x] Backend: auditoria da ciência do aviso na mesma transação; sem consentimento genérico no cadastro.
- [x] Banco: E2E e WhatsApp (seleção segura com ambiguidade/corrupção tratadas; scripts de backup alinhados).
- [x] Bancos locais: ACL restrita + Git ignore verificado (OneDrive/transição documentados).
- [x] Logs: redação de PII e headers sensíveis.
- [x] Android: release sem cleartext + network security config (CA interna/S10 pendentes).
- [x] Backup: GPG obrigatório no backup SSD + teste de cifra/restauração em lab.
- [x] Direitos: export/erase de lead e entregador.
- [ ] Links para documentos públicos (bloqueado até revisão).
- [ ] Porta de entrada do titular/consentimentos centralizados (backend).
- [ ] Tokens do painel fora de `localStorage` (S1) e MFA admin (S4).
- [ ] Roles PostgreSQL executados (script pronto) e nome do banco de produção migrado.

## Fase G — Testes e homologação — 🟡 parcial
- [x] Testes móveis (319) e typecheck móvel OK.
- [x] `test_public_signup` (18), `test_log_redaction` (15), `test_lgpd_extra` (7) OK.
- [x] `whatsapp` seleção de banco (11) e typecheck OK.
- [x] Testes frontend de cadastro público (24) OK.
- [x] Teste novo de recusa de consentimento no mobile e de configuração Android.
- [x] Lab GPG/SQLite sintético: cifra, decifra e `integrity_check` OK.
- [ ] Testes E2E/regressão completos e homologação em produção — não executados nesta sessão.
- [ ] Teste de restauração completa no host/PostgreSQL isolado.
- [ ] Homologação física no S10 (GPS, TLS/CA interna, WebSocket).

## Fase H — Revisão jurídica e aprovação — ⬜ pendente
- [ ] Preencher lista de pendências do responsável.
- [ ] Revisão com advogado.
- [ ] Aprovar publicação e registrar versão/data.

## Regra de parada

Não avançar publicando documentos com marcadores nem "declarar conformidade".
Continuar as frentes independentes (código/documentação) mesmo com pendências
externas.
