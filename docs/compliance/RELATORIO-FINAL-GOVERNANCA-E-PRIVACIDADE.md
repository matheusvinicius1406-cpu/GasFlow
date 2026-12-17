# Relatório Final — Governança, LGPD, Segurança e Privacidade

**Projeto:** GasFlow
**Data:** 2026-12-17
**Escopo executado:** repositório local `GasFlow/` (código, configuração,
documentação e bancos locais em modo somente leitura).
**Não acessado:** PostgreSQL de produção no Home Server, backups externos,
dispositivos Android físicos, painel em navegador real.
**Nenhum commit/push foi feito.** O estado inicial do Git foi preservado.

> Este relatório registra apenas o que foi observado e comprovado no escopo.
> Não declara conformidade integral. Nenhum documento público foi publicado.

---

## 1. Estado inicial

- Branch `main`, commit `37ea792`, com alterações prévias não commitadas em
  backend/frontend/mobile/whatsapp/compose/testes. Lista completa em
  `internal/evidencias/00-estado-inicial-git.md`.
- Documentação extensa em `docs/` (arquitetura, segurança, relatórios
  históricos). Não existia `docs/compliance/`.
- Bancos locais encontrados: `backend/gasflow.db` (83 tabelas, 8.585 clientes,
  1 admin), `whatsapp/data/app.db` (13 tabelas, 8.590 contatos),
  `desktop/data/app.db` (0 contatos), `gasflow.db` raiz (vazio).
- Nenhum arquivo/banco existente foi apagado, movido ou renomeado.

## 2. Sistemas auditados

Backend FastAPI, Frontend React/Vite, Driver PRO (React Native/Android),
Desktop Electron, serviço WhatsApp Baileys, agente, relay, compose de
produção/lab/E2E/Home Server, scripts de backup/deploy, migrations e bancos
SQLite locais. PostgreSQL de produção: não acessado.

## 3. Bancos encontrados

| Nome atual | Motor | Ambiente | Finalidade |
|---|---|---|---|
| `gasflow` | PostgreSQL | Produção (Home Server) | Núcleo comercial |
| `gasflow_lab` | PostgreSQL | Lab/homologação | Validação isolada |
| `gasflow_e2e_core` | PostgreSQL | E2E | Testes sintéticos (renomeado de `gasflow_e2e`) |
| `backend/gasflow.db` | SQLite | Desenvolvimento | Dev local (contém PII real) |
| `gasflow.db` (Desktop) | SQLite | Produção local Desktop | Operação do Desktop |
| `gasflow_whatsapp.sqlite3` / `app.db` | SQLite | Produção WhatsApp | Contatos/campanhas/preferências |
| `BAILEYS_AUTH_DIR` | Arquivos | Produção WhatsApp | Sessão/credenciais Signal |
| `GASFLOW_PROOF_DIR` | Arquivos | Produção | Comprovantes foto/assinatura |
| `WA_UPLOADS_DIR` | Arquivos | Produção | Mídia WhatsApp |
| Backups (`backups_data`, SSD externo) | Arquivos | Produção | Recuperação |
| Redis | Redis | Produção | Rate limit/aprovações/pub-sub (efêmero) |
| Logs | stdout/arquivo | Produção | Observabilidade (contém IP) |

## 4. Nomes e finalidades

Ver `04-INVENTARIO-BANCOS.md`: convenção `gasflow_<ambiente>_<dominio>`,
unidade proprietária, classificação, retenção, backup, usuários técnicos e
plano de transição reversível. Produção **não** foi renomeada.

## 5. Dados pessoais identificados

Clientes (nome, telefone, e-mail, endereço, GPS, observações, preferência
marketing), pedidos/entregas (endereço, comprovantes, coordenadas), entregadores
(nome, telefone, placa, CPF/CNH, credenciais), financeiro (`holder_document`,
pagamentos), conversas/mensagens WhatsApp, leads do site, usuários
administrativos (nome, e-mail, hash de senha, IP/UA), rastreamento
(localização/histórico), IA (conversas/metadados), auditoria (before/after,
IP). Nenhum dado sensível/biometria identificado. Detalhe em
`02-INVENTARIO-DADOS.md`.

## 6. Fluxos de dados

Cliente/WhatsApp/Web/App → backend/WhatsApp → PostgreSQL/SQLite/arquivos →
painel/entregador/relay → terceiros (IA, mapas/CEP, mensageria, túnel, update).
Fluxo de GPS: ingestão com janela de trabalho, histórico + última posição,
purge 90 dias, rastreio público sem PII. Fluxo de IA com `AIPrivacyGuard`.
Detalhe em `05-ARQUITETURA-E-FLUXO-DADOS.md`.

## 7. Bases legais

Propostas por finalidade em `06-MATRIZ-BASES-LEGAIS.md`: contrato (cadastro,
pedido, entrega, comprovante, geocoding), obrigação legal/fiscal (registros),
legítimo interesse (segurança, reativação com opt-out, avaliar GPS), e
consentimento só onde cabível (marketing sem relação prévia, leads a definir).
**Todas pendentes de revisão jurídica.** LIA em `16-LEGITIMO-INTERESSE.md`.

## 8. Fornecedores

WhatsApp/Meta (Baileys), OpenRouter, Groq, Gemini (desligado default),
SambaNova, Z.AI, Cohere, Hugging Face (opt-in), Cloudflare Workers AI,
Nominatim/Overpass/ViaCEP/BrasilAPI/PontoFato, tiles OSM, Google Fonts, zrok,
GitHub Pages, relay, PSP (mock por padrão). Inventário e lacunas em
`13-FORNECEDORES-E-OPERADORES.md`.

## 9. Transferências internacionais

Mapeadas em `14-TRANSFERENCIA-INTERNACIONAL.md`: provedores de IA, mapas OSM,
tiles OSM (navegador), Google Fonts (navegador), zrok, GitHub Pages, relay,
WhatsApp/Meta. Mecanismo legal da Res. 19/2024 **pendente de definição
jurídica**.

## 10. Cookies

Nenhum cookie HTTP ou opcional encontrado. Sem analytics/ads/pixels. Mapeados
`localStorage` (tokens, tema, cadastro pendente), AsyncStorage (consentimento),
WebSocket, Google Fonts e tiles OSM. **Banner de cookies não foi criado** porque
não há cookies opcionais (evitar consentimento fictício). Detalhe em
`08-INVENTARIO-COOKIES.md`.

## 11. Formulários

Inventariados: login do painel (usuário/senha, sem consentimento), cadastro
público por convite (nome, WhatsApp, endereço, complemento opcional, ciência
do aviso), login/cadastro do entregador (via app/QR), formulários
operacionais de clientes/pedidos/produtos/financeiro/WhatsApp, leads do site
(`/leads`, `/demo-request`). **Alterado:** cadastro público deixou de pedir
"autorizo" genérico e passa a declarar ciência do Aviso de Privacidade com
prova em auditoria. Lacuna: formulários de lead sem aviso de privacidade.

## 12. Segurança

Controles existentes: bcrypt, JWT+refresh com rotação/revogação, QR pairing,
RBAC, isolamento por tenant, service credentials com rotação, rate limit,
security headers/CSP/HSTS, CORS restrito, redação de logs, validação/re-codificação
de comprovantes (remove EXIF), rastreio público opaco sem PII, WebSocket
autorizado, `AIPrivacyGuard`, mobile sem background location e com
`allowBackup=false`, backups com verificação/restauração testáveis.
Lacunas registradas (S1–S12): MFA admin ausente, tokens em `localStorage`,
cleartext Android, Superusuário Postgres da app, PII em `before/after` de
auditoria, sem SAST/DAST, keystore de debug versionado, GPG de backup
condicional, criptografia em repouso do SQLite, etc. Detalhe em
`09-POLITICA-SEGURANCA.md` e `15-AVALIACAO-RISCOS-RIPD.md`.

## 13. Políticas criadas

`09-POLITICA-SEGURANCA.md`, `10-MATRIZ-ACESSO.md`, `07-POLITICA-RETENCAO-DESCARTE.md`,
`11-GESTAO-INCIDENTES.md`, `12-DIREITOS-TITULARES.md`, `18-DESENVOLVIMENTO-SEGURO.md`,
`19-BACKUP-RESTAURACAO.md`, `20-TERMOS-E-DOCUMENTOS.md`, `21-PLANO-DE-ADEQUACAO.md`,
além dos procedimentos internos.

## 14. Termos criados

Rascunhos em `public/`: `politica-de-privacidade.md`,
`politica-de-cookies.md`, `termos-de-uso.md`,
`aviso-privacidade-clientes.md`, `aviso-privacidade-driver.md`.
Todos contêm `[PENDENTE DE CONFIRMAÇÃO PELO RESPONSÁVEL]` e **não foram
publicados nem vinculados na interface**.

## 15. Modificações de código

| Arquivo | Mudança |
|---|---|
| `mobile/src/logic/session.ts` | aceite **ou** recusa de consentimento; `hasConsentDecision()`; persistência |
| `mobile/src/screens/ConsentScreen.tsx` | texto correto do GPS; botão de recusa; explicação de serviço em primeiro plano |
| `mobile/src/navigation/RootNavigator.tsx` | gate por decisão (aceite/recusa), não bloqueia recusa |
| `mobile/src/containers/wired.tsx` | rastreamento só inicia com aceite vigente; perfil recebe recusa |
| `mobile/src/screens/ProfileScreen.tsx` | exibe recusa e GPS desligado |
| `mobile/tests/session.test.ts` | testes de recusa/persistência/aceite posterior |
| `backend/app/presentation/api/public_signup.py` | ciência do aviso + auditoria `LGPD_PRIVACY_NOTICE_ACK` sem PII |
| `frontend/src/features/public-signup/InviteSignupPage.tsx` | texto do checkbox/erro ajustado |
| `whatsapp/src/db.ts` | `WA_DB_PATH` + nome canônico com fallback legado `app.db` |
| `docker-compose.e2e.yml` | banco `gasflow_e2e_core` |
| `.env.example` | nome canônico `gasflow_prod_core` com nota de transição |
| `scripts/security/protect-local-data.ps1` | ACL restrita/reversível das bases SQLite locais (2ª etapa) |
| `whatsapp/src/dbPath.ts`, `whatsapp/src/db.ts` | Seleção segura do banco WhatsApp + `integrity_check` (2ª etapa) |
| `whatsapp/tests/db-path.test.ts` | 11 testes de seleção/corrupção/backup (2ª etapa) |
| `backend/app/application/coupon/referral_service.py`, `public_signup.py` | Ciência do aviso na mesma transação; rollback em falha (2ª etapa) |
| `backend/app/core/logging.py` | Redação de CPF, telefone, e-mail, coordenadas e headers (2ª etapa) |
| `mobile/android/.../AndroidManifest.xml` + `network_security_config.xml` | Cleartext bloqueado em release (2ª etapa) |
| `deploy/home-server/backup-ssd.sh`, `backup-lab.sh`, `restore-verify-ssd-whatsapp.sh` | GPG obrigatório + resolução segura do SQLite WhatsApp (2ª etapa) |
| `deploy/home-server/postgres-roles.sql` | Roles PostgreSQL de menor privilégio (script, não executado) |
| `backend/app/application/lgpd/use_cases.py`, `presentation/api/lgpd.py`, `main.py` | Export/erase de lead e entregador (2ª etapa) |

## 16. Migrations

**Nenhuma migration criada ou alterada.** Não houve mudança de schema. A prova
da ciência do aviso usa a tabela existente `auth_audit_log`.

## 17. Testes (executados nesta sessão)

| Comando | Resultado |
|---|---|
| `mobile`: `npm test` | **316 pass / 0 fail** (inclui novos testes de consentimento) |
| `mobile`: `npm run typecheck` | **OK** |
| `backend`: `pytest tests/test_public_signup.py tests/test_lgpd.py -q` | **25 pass** |
| `frontend`: `vitest run src/features/public-signup` | **24 pass** |
| `whatsapp`: `npx tsx --test tests/db-path.test.ts` (2ª etapa) | **11 pass** |
| `whatsapp`: `npm run typecheck` (2ª etapa) | **OK** |
| `backend`: `pytest tests/test_public_signup.py -q` (2ª etapa) | **18 pass** |
| `backend`: `pytest tests/test_log_redaction.py -q` (2ª etapa) | **15 pass** |
| `backend`: `pytest tests/test_lgpd_extra.py -q` (2ª etapa) | **7 pass** |
| `mobile`: `npm test` (2ª etapa, inclui config Android) | **319 pass / 0 fail** |
| Lab GPG/SQLite sintético | cifra/decifra/`integrity_check` **ok** |

Detalhe da 2ª etapa em `RELATORIO-CORRECOES-SEGURANCA-E-DADOS.md`.

**Não executados:** suíte completa do backend/frontend/Desktop/WhatsApp, E2E
Playwright, testes em PostgreSQL de produção/lab, teste de restauração de
backup, validação visual em navegador/dispositivo. Ver "o que não foi
verificado" no fechamento.

## 18. Falhas encontradas

1. Tela de consentimento do Driver PRO dizia "você pode recusar e usar o app",
   mas o gate **bloqueava** o uso sem aceite, e `useTrackingGate` iniciava o
   rastreamento com o login (sem checar consentimento). Corrigido.
2. Texto do GPS dizia "com o app aberto"; o app usa serviço em primeiro plano
   com notificação visível, iniciado pelo entregador. Corrigido.
3. Cadastro público usava "Autorizo..." como consentimento genérico para dados
   necessários ao contrato. Ajustado para declaração de ciência do aviso, com
   prova mínima.
4. `.env.example` e compose usavam nome genérico `gasflow`; E2E usava
   `gasflow_e2e`; arquivo SQLite do WhatsApp era `app.db`. Convenção aplicada
   onde era seguro; produção preservada com plano de transição.
5. Banco local de desenvolvimento contém **8.585 clientes reais** e o SQLite
   do WhatsApp contém **8.590 contatos reais** na máquina de desenvolvimento.
   Registrado como risco (não apagado por regra de preservação).
6. Documentação apontou lacunas de retenção (logs, leads, IA, geocode,
   auditoria), MFA, tokens em `localStorage`, cleartext Android, GPG
   condicional e papéis Postgres.

## 19. Correções

- Consentimento/rastreamento mobile (código + testes + typecheck).
- Texto e prova do cadastro público.
- Renomeação do banco E2E.
- Nome canônico do SQLite WhatsApp com compatibilidade retroativa.
- Nome canônico no `.env.example`.
- Documentação completa de inventário, base legal, riscos, retenção, cookies,
  fornecedores, transferência, ECA Digital, incidentes, direitos e plano.

## 20. Riscos residuais

Ver `15-AVALIACAO-RISCOS-RIPD.md` (R-01 a R-16). Principais: MFA ausente,
tokens em `localStorage`, backup sem GPG obrigatório, rastreamento de
trabalhador (RIPD/base legal), PII em provedores de IA, retenção não definida
em logs/leads/IA/auditoria, SQLite sem criptografia em repouso, transferência
internacional sem mecanismo formal, dados reais no ambiente de dev.

## 21. Informações pendentes do responsável

1. Razão social/nome, CNPJ/CPF, endereço, e-mail e telefone de contato.
2. E-mail/telefone do canal de privacidade e de direitos dos titulares.
3. Encarregado (DPO) — nome/contato — ou justificativa de dispensa.
4. Representante legal.
5. Regras comerciais reais: preços, prazos, áreas de entrega, cancelamento,
   arrependimento, formas de pagamento.
6. Definição de controlador/operador por fluxo e contratos com terceiros.
7. Prazos de retenção fiscais/contratuais (contabilidade/jurídico).
8. Decisão sobre Google Fonts/tiles OSM (auto-hospedar?).
9. Existência de site institucional público fora deste repositório (ECA
   Digital).
10. Responsáveis nominais por incidente (técnico, jurídico).

## 22. Itens para revisão jurídica

Ver `01-MATRIZ-LEGAL.md` §4: enquadramento de pequeno porte/alta risco, base
legal do GPS de trabalhador, prazos de retenção, transferência internacional
(Res. 19/2024), aplicabilidade do ECA Digital, controlador/operador, textos
públicos finais, cláusulas de termos/CDC.

## 23. Aprovações necessárias

- Advogado: textos públicos, bases legais, RIPD, contratos/DPA, transferência.
- Representante legal: preenchimento dos dados, aprovação e publicação.
- Responsável técnico: execução do plano de banco (roles + renomeação) e
  ações S1–S12 em produção.

## 24. Percentuais de conclusão (por frente — atualizado 2026-12-17, 2ª etapa)

| Frente | % | Justificativa |
|---|---|---|
| Proteção dos bancos | 70% | ACL restrita aplicada e Git ignore verificado; OneDrive, criptografia de disco e produção inalterados |
| Separação de ambientes | 70% | E2E nomeado, seleção WhatsApp segura com testes, compose isolado; banco/roles de produção não migrados |
| Segurança de autenticação | 55% | bcrypt, rotação/revogação, Keystore mobile; tokens do painel em `localStorage` e MFA ausente |
| Segurança de comunicação | 55% | release Android sem cleartext + config; CA interna do Home Server e teste no S10 pendentes |
| Backup e recuperação | 60% | GPG obrigatório no backup SSD; cifra/decifra/restauração SQLite em lab; restauração completa do host pendente |
| Privacidade | 70% | ciência do aviso transacional, redação de PII em logs, direitos de lead/entregador; retenção e bases legais pendentes |
| GPS | 75% | recusa bloqueia rastreamento com testes; política de retenção/purge existente; homologação física no S10 pendente |
| Direitos dos titulares | 70% | export/erase de cliente, lead e entregador com auditoria; usuários/WhatsApp manuais; canal oficial pendente |
| Documentação | 88% | 21 docs + públicos + internos + novo relatório; marcadores jurídicos pendentes |
| Revisão jurídica | 0% | depende de advogado/responsável |
| Homologação física | 35% | testes focados passaram; suíte completa/E2E/S10/PostgreSQL real não executados |
| Prontidão para produção | 15% | controles avançaram; S1/S4/OneDrive/BitLocker/retenção/canal oficial pendentes; **não publicar documentos** |

> Percentuais não representam conformidade: medem apenas o avanço técnico
> verificável dentro do escopo local. Nenhum item chega a 100% sem prova em
> produção/homologação e revisão humana.

## Limites do que foi verificado

- **Verificado:** leitura de código/config de todo o sistema; testes focados
  listados; typecheck mobile; inspeção somente leitura dos SQLite locais;
  consulta a fontes oficiais (Lei 15.352/2026, Res. 15/2024, ECA Digital e Guia
  de Aferição de Idade).
- **Não verificado:** comportamento em produção/Home Server, PostgreSQL real,
  restauração de backup, mitigação de XSS em navegador real, E2E Playwright,
  suíte completa de regressão, dispositivo Android físico, painel visual.
- **Não alterado:** bancos existentes, migrations, histórico Git, documentos
  históricos, publicação de termos/políticas.
