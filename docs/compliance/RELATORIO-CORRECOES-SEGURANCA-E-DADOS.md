# Relatório de Correções de Segurança e Dados — Segunda Etapa

**Projeto:** GasFlow
**Data:** 2026-12-17
**Base:** continuação de `RELATORIO-FINAL-GOVERNANCA-E-PRIVACIDADE.md`
**Escopo:** repositório local `GasFlow/` (código, configuração, ACL local,
testes, documentação). **Sem commit/push/merge.**
**Não acessado:** PostgreSQL de produção/Home Server, Docker/SSD reais,
Samsung S10 físico, navegador real, OneDrive (histórico de sincronização).

> Este relatório registra somente o que foi executado e observado.
> Não declara conformidade integral nem imunidade jurídica.

---

## 1. Estado anterior (herdado da primeira etapa)

- Documentação `docs/compliance/` criada; bancos locais identificados:
  `backend/gasflow.db` (≈8.585 clientes), `whatsapp/data/app.db` (≈8.590
  contatos), `desktop/data/app.db` (vazio).
- Mobile: recusa de consentimento de GPS já não bloqueia o app e o
  rastreamento só inicia com aceite vigente.
- Cadastro público: checkbox virou declaração de ciência do Aviso de
  Privacidade; auditoria em `auth_audit_log` era **best-effort** (podia falhar
  depois do cadastro confirmado).
- WhatsApp: existia fallback simples `app.db` → `gasflow_whatsapp.sqlite3`,
  sem tratar ambiguidade nem corrupção.
- `android:usesCleartextTraffic="true"` no manifest principal (valia também
  para release).
- Backup SSD com GPG **condicional**.
- `auth_audit_log`, logs e bases locais com lacunas de proteção.

## 2. Estado final — o que mudou

### 2.1 Proteção das bases SQLite locais

- Confirmado por `git check-ignore -v` que `backend/gasflow.db`,
  `whatsapp/data/app.db` e `desktop/data/app.db` estão ignorados; nenhum
  `.db`/`.sqlite3` atual está rastreado. Histórico tem apenas
  `_legado_raiz/gasflow.db` e `data/prototype-contacts/app.db` (antigos);
  histórico remoto não foi reescrito.
- `scripts/security/protect-local-data.ps1` aplicado: remove herança de ACL e
  restringe os bancos (e `-wal`/`-shm`) e diretórios de backup ao usuário
  atual, `SYSTEM` e `Administrators`. Antes, o grupo local herdado
  `CodexSandboxUsers` tinha leitura. Reversível com `-Restore`.
- OneDrive: pasta sincronizada identificada; **nada foi movido**. Plano de
  transição reversível registrado em `04-INVENTARIO-BANCOS.md §5.1` e evidência
  em `internal/evidencias/02-protecao-bases-locais-2026-12-17.md`.
- BitLocker em `C:` consultado: descriptografado / proteção desligada. Não
  ativado (risco de bloqueio sem chave de recuperação definida).
- Nenhum banco real foi apagado, movido ou renomeado.

### 2.2 Seleção segura do banco WhatsApp

- Novo `whatsapp/src/dbPath.ts` (resolução pura) usado por `whatsapp/src/db.ts`:
  1. `WA_DB_PATH` inexistente ou diretório → erro claro, nada é criado.
  2. Só `app.db` → usa legado.
  3. Só `gasflow_whatsapp.sqlite3` → usa canônico.
  4. Ambos idênticos → usa canônico.
  5. Ambos diferentes → `AMBIGUOUS_DB`, interrompe sem mesclar/apagar.
  6. Nenhum → instalação nova cria canônico.
- Banco existente passa por `PRAGMA integrity_check` antes de abrir; corrompido
  falha sem criar base vazia por cima.
- Decisão registrada em log JSON sem PII (`db.selected`).
- Scripts `backup-lab.sh`, `backup-ssd.sh` e `restore-verify-ssd-whatsapp.sh`
  passaram a resolver o caminho pela mesma regra (evita backup do arquivo
  errado após a transição para o nome canônico).
- Testes: `whatsapp/tests/db-path.test.ts` — **11 pass / 0 fail**, incluindo
  `VACUUM INTO` + restauração com contagem preservada.

### 2.3 Cadastro público — ciência do Aviso transacional

- `ReferralService.complete_signup` recebe `privacy_ack` e grava
  `LGPD_PRIVACY_NOTICE_ACK` **na mesma transação** do cliente, cupom e
  indicação. Falha de auditoria faz rollback de tudo (não há sucesso sem
  evidência).
- Reenvio do mesmo telefone continua idempotente: não duplica a prova.
- Prova contém apenas versão (`1.0`), canal, data e vínculo com o código do
  cliente; sem nome, telefone ou endereço nos detalhes.
- Testes: `backend/tests/test_public_signup.py` — **18 pass** (inclui versão,
  ausência de PII, idempotência e rollback em falha de auditoria).
- Documento público segue **rascunho não publicado** (identidade jurídica
  pendente); o formulário continua sem link para documento inexistente.

### 2.4 Logs — redação de credenciais e PII

- `backend/app/core/logging.py`: além de `token=/password=/key=`, agora redige
  `Authorization`/`X-GasFlow-Key`, CPF, e-mail, coordenadas rotuladas
  (`lat`/`lng`) e telefone (máscara com 2 últimos dígitos). Exceções
  registradas também passam pela redação.
- Testes: `backend/tests/test_log_redaction.py` — **15 pass**.
- Não foi feita retenção/expurgo automático de logs (permanece pendente).

### 2.5 Android — sem cleartext em produção

- `mobile/android/app/src/main/AndroidManifest.xml`: release com
  `usesCleartextTraffic="false"` e `networkSecurityConfig`.
- `res/xml/network_security_config.xml` (main): `cleartextTrafficPermitted="false"`,
  confia apenas em CAs do sistema, sem trust-all e sem `<certificates src="user">`.
- Build debug separado (`src/debug/...`) continua permitindo HTTP local para
  desenvolvimento.
- Testes: `mobile/tests/security-config.test.ts` — **3 pass**.
- **Pendente:** empacotar o certificado público da CA interna do Home Server em
  `res/raw` + `trust-anchors` (não há certificado no repositório) e validar no
  S10: TLS válido, certificado inválido, hostname errado, troca de IP, DNS,
  offline, reconexão, WebSocket e upload.
- **Risco de regressão:** se o servidor LAN anunciar apenas `http://`, o release
  bloqueia (comportamento desejado) e cai para nuvem/offline até a CA/HTTPS
  estar configurada.

### 2.6 Backup — GPG obrigatório e teste de restauração em lab

- `deploy/home-server/backup-ssd.sh`: sem `GASFLOW_BACKUP_GPG_RECIPIENT`
  (ou identidade equivalente) aborta com exit 3 e nada é escrito. Exceção
  apenas para `GASFLOW_BACKUP_TEST_SANDBOX=1` (testes).
- Teste de laboratório com chave GPG descartável: SQLite sintético → cifrado
  AES256 para chave pública (sem cabeçalho de texto claro) → decifrado →
  `PRAGMA integrity_check=ok`, contagem preservada. Chave e arquivos temporários
  removidos; nenhum dado real usado.
- **Não verificado:** execução completa no host com Docker/SSD/identidade reais;
  chave privada de recuperação fora do host; teste de restauração do
  PostgreSQL.

### 2.7 PostgreSQL — roles de menor privilégio (preparado)

- `deploy/home-server/postgres-roles.sql`: `gasflow_migrator` (DDL/DML) e
  `gasflow_app` (apenas DML, sem superusuário/criar banco/criar role), grants
  em schema, tabelas e sequências, `ALTER DEFAULT PRIVILEGES`.
- Procedimento `internal/procedimentos/roles-postgresql.md` com testes de
  aceite e reversão.
- **Não executado** em `gasflow_lab` nem produção (sem acesso ao PostgreSQL).

### 2.8 Direitos dos titulares — leads e entregadores

- Novos casos de uso em `backend/app/application/lgpd/use_cases.py`:
  - Lead: exportação e anonimização idempotente (`site_leads`).
  - Entregador: exportação sem hash de senha e sem PII de clientes das
    entregas; anonimização do cadastro, revogação de sessões/refresh tokens,
    remoção de localizações/histórico e invalidação de rastreio público
    (`tracking_epoch`), preservando entregas.
- Endpoints administrativos em `backend/app/presentation/api/lgpd.py`:
  `GET/DELETE /lgpd/leads/{id}/...` e `GET/DELETE /lgpd/drivers/{codigo}/...`;
  export exige `customer.write`, anonimização exige `customer.*`; auditoria sem
  PII. Nenhum endpoint público.
- Testes: `backend/tests/test_lgpd_extra.py` — **7 pass**.
- **Pendente:** usuários administrativos (manual, com revisão), contatos do
  WhatsApp (procedimento manual), canal oficial de titulares e protocolo
  persistido.

### 2.9 Sessões e tokens

- Mobile já usa Keychain/Keystore para access/refresh/servidor
  (`tokenStorage.ts`, `refreshStorage.ts`); Desktop usa `secrets-store`.
- **Frontend web ainda usa `localStorage`** para access/refresh tokens (S1).
  A migração para cookie `HttpOnly; Secure; SameSite` + CSRF exige mudar login,
  refresh, logout, CORS e testes do painel/Desktop. **Plano por etapas
  registrado** em `09-POLITICA-SEGURANCA.md` (S1); não foi feita troca parcial
  que apenas movesse o risco de lugar.
- MFA administrativo (S4) permanece ausente.

## 3. Arquivos alterados/criados nesta etapa

| Arquivo | Mudança |
|---|---|
| `scripts/security/protect-local-data.ps1` | ACL restrita/reversível das bases locais |
| `whatsapp/src/dbPath.ts` | Resolução segura do banco (pura) |
| `whatsapp/src/db.ts` | Usa `dbPath.ts` + `integrity_check` + log da decisão |
| `whatsapp/tests/db-path.test.ts`, `tests/fixtures/open-db.ts` | 11 testes de seleção/corrupção/backup/restauração |
| `backend/app/application/coupon/referral_service.py` | Prova de ciência na mesma transação; replay idempotente |
| `backend/app/presentation/api/public_signup.py` | Envia `privacy_ack`; remove auditoria best-effort |
| `backend/tests/test_public_signup.py` | 3 testes novos de prova/rollback |
| `backend/app/core/logging.py` | Redação de PII/headers em logs e exceções |
| `backend/tests/test_log_redaction.py` | 4 testes novos |
| `mobile/android/app/src/main/AndroidManifest.xml` | Cleartext bloqueado + networkSecurityConfig |
| `mobile/android/app/src/main/res/xml/network_security_config.xml` | Config de produção (system only) |
| `mobile/android/app/src/debug/res/xml/network_security_config.xml` | Config de debug isolada |
| `mobile/tests/security-config.test.ts` | 3 testes de configuração |
| `deploy/home-server/backup-ssd.sh` | GPG obrigatório (exceto sandbox de teste) |
| `deploy/home-server/backup-lab.sh`, `restore-verify-ssd-whatsapp.sh` | Resolução segura do SQLite WhatsApp |
| `deploy/home-server/postgres-roles.sql` | Script de roles (não executado) |
| `backend/app/application/lgpd/use_cases.py`, `__init__.py` | Casos de uso lead/entregador |
| `backend/app/presentation/api/lgpd.py`, `backend/app/main.py` | Endpoints administrativos LGPD |
| `backend/tests/test_lgpd_extra.py` | 7 testes |
| `docs/compliance/*` | Atualização de 04, 09, 12, 15, 19, README, índice + novos relatório, evidência e procedimento |

**Migrations:** nenhuma criada nesta etapa (sem mudança de schema).

## 4. Testes executados

| Comando | Resultado |
|---|---|
| `whatsapp`: `npx tsx --test tests/db-path.test.ts` | **11 pass / 0 fail** |
| `whatsapp`: `npm run typecheck` | **OK** |
| `backend`: `pytest tests/test_public_signup.py -q` | **18 pass** |
| `backend`: `pytest tests/test_log_redaction.py -q` | **15 pass** |
| `backend`: `pytest tests/test_lgpd_extra.py -q` | **7 pass** |
| `mobile`: `npm test` | **319 pass / 0 fail** (inclui os 3 testes de segurança Android) |
| `mobile`: `node --test tests/security-config.test.ts` | **3 pass** (execução isolada) |
| `mobile`: `npm run typecheck` | **OK** |
| Lab GPG/SQLite sintético | cifra/decifra/integrity_check **ok** |
| `bash -n` nos scripts alterados | **OK** |

**Não executados:** suíte completa do backend/frontend/Desktop/WhatsApp, E2E
Playwright, testes em PostgreSQL isolado/produção, backup/restauração completa
no host, build Android release, homologação no S10, verificação visual do
painel.

## 5. Pendências que dependem do responsável

1. Identidade jurídica/contatos/encarregado e regras comerciais (documentos
   públicos continuam rascunho, **não publicar**).
2. Configurar chave pública GPG na identidade do backup e guardar a chave
   privada de recuperação fora do host.
3. Autorizar janela para: executar `postgres-roles.sql` em `gasflow_lab` e
   depois produção; migrar nome do banco de produção; mover bases locais para
   fora do OneDrive; ativar BitLocker com chave de recuperação.
4. Fornecer ou autorizar a obtenção do certificado público da CA interna do
   Home Server para empacotar no release Android; testar no S10.
5. Confirmar prazos de retenção (logs, leads, IA, geocódigo, auditoria) e
   contratação de mecanismo de transferência internacional.
6. Definir canal oficial de titulares e encarregado; revisar com advogado.

## 6. Itens para advogado

Ver `01-MATRIZ-LEGAL.md §4`: bases legais (GPS de trabalhador, legitimidade de
interesse), prazos de retenção, controlador/operador, transferência
internacional (Res. 19/2024), ECA Digital, textos públicos e cláusulas
consumeristas.

## 7. Limitações e riscos residuais

- Bases reais continuam no disco e em pasta OneDrive; ACL reduz acesso local,
  mas não impede sincronização para a nuvem nem leitura por administrador.
  Avaliar histórico do OneDrive e tratar eventual exposição como incidente.
- BitLocker desligado.
- Frontend com tokens em `localStorage` e MFA ausente.
- Sem criptografia em repouso nos SQLite do Desktop/WhatsApp.
- Sem prazos automáticos de expurgo para logs, leads, IA, geocódigo e
  auditoria.
- Testes de hardware/homologação (S10, PostgreSQL real, restauração completa)
  não executados.
