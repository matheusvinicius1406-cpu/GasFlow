# 04 — Inventário e Nomeação de Bancos de Dados

**Data:** 2026-12-17
**Convenção adotada:** `gasflow_<ambiente>_<dominio>` (PostgreSQL) e
`gasflow_<servico>_<ambiente>.sqlite3` (SQLite).
**Regra:** nenhum banco de produção foi renomeado, apagado ou migrado nesta
missão. A transição é copiar + verificar + trocar configuração com janela de
reversão.

## 1. Registro canônico

| Identificador | Motor | Nome atual (físico) | Ambiente | Serviço proprietário | Finalidade | Classificação | Usuários técnicos | Retenção | Backup |
|---|---|---|---|---|---|---|---|---|---|
| `gasflow_prod_core` | PostgreSQL | `gasflow` (default do compose) | Produção (Home Server) | Backend | Núcleo comercial: clientes, pedidos, entregas, financeiro, WhatsApp, auth, auditoria, IA | Confidencial/Restrita | backend | Conforme `07` | `backups_data` + SSD externo + snapshot — ver `19` |
| `gasflow_lab` | PostgreSQL | `gasflow_lab` | Homologação/lab | Backend | Validação isolada | Confidencial | backend lab | Descartável | Backup de lab |
| `gasflow_e2e_core` | PostgreSQL | `gasflow_e2e_core` (renomeado nesta missão de `gasflow_e2e`) | E2E | Backend/Playwright | Testes end-to-end com dados sintéticos | Interna | e2e | Descartável | Não |
| `gasflow_dev_core` | SQLite | `backend/gasflow.db` (legado) | Desenvolvimento | Backend local | Desenvolvimento com dados reais existentes na máquina | **Restrita (PII real)** | Desenvolvedor local | Não definida | `backend/gasflow.db.backups/` (5 cópias automáticas) |
| `gasflow_desktop_core` | SQLite | `%AppData%/gasflow-desktop/gasflow.db` | Produção local (Desktop) | Backend embutido no Desktop | Operação local do Desktop | Restrita | App Desktop | Enquanto instalado | Backup interno do Desktop |
| `gasflow_whatsapp.sqlite3` | SQLite | `WA_DB_PATH` ou `DATA_DIR/app.db` (legado) | Produção local/serviço | Serviço WhatsApp (Baileys) | Contatos, listas, preferências, campanhas, envios | Restrita | whatsapp | `WHATSAPP_RETENTION_DAYS` (default 7) | Volume/backup do host |
| `whatsapp_auth` | Arquivos | `BAILEYS_AUTH_DIR/{accountId}` | Produção | WhatsApp (Baileys) | Credenciais e chaves Signal da sessão | **Restrita** | whatsapp | Até desconexão/revogação | Incluído no backup do host — validar criptografia |
| `gasflow_proofs` | Arquivos | `GASFLOW_PROOF_DIR` (default `var/proofs`) | Produção | Backend | Fotos/assinaturas de comprovante | Confidencial | backend | Validar com jurídico | Incluído no backup do host |
| `whatsapp_uploads` | Arquivos | `WA_UPLOADS_DIR` | Produção | WhatsApp | Mídia recebida/enviada | Confidencial | whatsapp | Validar | Host |
| `gasflow_redis` | Redis | `redis:6379` | Produção | Backend | Rate limit, aprovações, pub/sub | Interno | backend, workers | Efêmero | Não (dados regeneráveis) |

> **Observação importante:** o backend é *multiempresa por `tenant_id`* no
> mesmo banco (não SaaS multi-instância). Por isso não se cria um banco por
> tenant — a integridade transacional entre pedidos, entregas e financeiro
> depende do mesmo banco. A separação exigida é por **ambiente** e por
> **serviço/domínio de alto risco**, não por multiplicar bancos.

## 2. Separação de ambientes (verificação)

| Regra | Evidência | Status |
|---|---|---|
| Produção não usa banco de dev | `docker-compose.prod.yml` / Home Server usam PostgreSQL; dev usa SQLite | ✅ por configuração |
| E2E não usa banco operacional | `docker-compose.e2e.yml` usa `gasflow_e2e_core` próprio e credenciais fixas de teste | ✅ corrigido nesta missão |
| Testes não usam dados reais | `backend/tests/conftest.py` redireciona engine para SQLite temporário e limpa env operacional | ✅ |
| Lab separado de produção | `deploy/home-server/.env.lab` com `POSTGRES_DB=gasflow_lab` e testes que impedem herança de `DATABASE_URL` | ✅ |
| Sessão WhatsApp separada do núcleo comercial | SQLite do WhatsApp em volume/serviço próprio; backend recebe via API | ✅ |
| Redis sem dados permanentes de negócio | Usado em rate limit, fila de aprovação e pub/sub | ✅ (revisar TTLs) |
| Backups fora de diretório público | Volume `/app/backups` + SSD externo; `frontend/public` não contém backup | ✅ |
| Credenciais de dev sem acesso à produção | `backend/.env` local usa SQLite; produção usa segredos do host | ✅ (confirmar firewall/VPN no host) |

## 3. PostgreSQL: papéis e privilégios

| Papel | Uso | Estado |
|---|---|---|
| `gasflow` (prod) / `gasflow_lab` (lab) | Usuário da aplicação e dono do banco no compose/prod | **Lacuna:** não há separação de role de migração x aplicação x leitura. Recomendação: criar roles distintas e remover superusuário da aplicação. `POSTGRES_USER` do container é superusuário. |
| Migrations | `alembic upgrade head` | Executado pelo gate/startup — deve usar role com DDL; aplicação em runtime deve usar role sem DDL (pendente) |

**Ação recomendada (não executada — exige janela de produção):**
1. Criar `gasflow_app` (DML apenas) e `gasflow_migrator` (DDL).
2. Trocar `DATABASE_URL` do backend para `gasflow_app`.
3. Manter `gasflow`/superusuário apenas para administração e backup.
4. Testar em `gasflow_lab` antes.

**Preparado nesta missão:** `deploy/home-server/postgres-roles.sql` (idempotente)
e o procedimento `internal/procedimentos/roles-postgresql.md`. Execução em
PostgreSQL isolado/produção **não foi feita** (sem acesso ao servidor).

## 4. Plano de transição de nomes (reversível, não destrutivo)

### 4.1 PostgreSQL produção `gasflow` → `gasflow_prod_core`
1. **Janela de manutenção** com backup verificado (`pg_dump -Fc` + restauração de teste).
2. Parar backend/workers (não apagar o banco antigo).
3. Criar `gasflow_prod_core` e restaurar o dump; validar contagens e `alembic_version`.
4. Apontar `POSTGRES_DB`/`DATABASE_URL` para `gasflow_prod_core` e subir.
5. Validar `/health`, login, pedido de teste, leitura de contagens.
6. **Reversão:** trocar as variáveis de volta para `gasflow` e reiniciar.
7. Só após período de estabilidade, arquivar o banco antigo (não excluir sem autorização).

### 4.2 SQLite WhatsApp `app.db` → `gasflow_whatsapp.sqlite3`
- Seleção segura implementada em `whatsapp/src/dbPath.ts` e usada por
  `whatsapp/src/db.ts` e pelos scripts de backup:
  1. `WA_DB_PATH` definido e inexistente ou diretório → **erro claro**, nada é criado.
  2. Só `app.db` legado → usa o legado (compatibilidade).
  3. Só `gasflow_whatsapp.sqlite3` → usa o canônico.
  4. Os dois existem e são idênticos → usa o canônico.
  5. Os dois existem e diferem → **interrompe** com `AMBIGUOUS_DB`; não escolhe,
     não mescla e não apaga.
  6. Nenhum existe → instalação nova cria o canônico.
  7. Banco existente corrompido (`PRAGMA integrity_check` ≠ ok) → falha sem
     criar base vazia por cima.
- Testes: `whatsapp/tests/db-path.test.ts` (11 cenários, incluindo backup
  `VACUUM INTO` + restauração).
- Migração manual da instalação existente: parar o serviço, copiar `app.db`
  para `gasflow_whatsapp.sqlite3` (ou `VACUUM INTO`), verificar abertura e
  contagens, e então definir `WA_DB_PATH`. O arquivo antigo permanece como
  reversão.

### 4.3 SQLite Desktop `gasflow.db`
- Mantido para não quebrar instalações. Nome canônico documentado como
  `gasflow_desktop_core`; renomear exige migração no primeiro boot e teste em
  instalação limpa + atualização. **Não executado.**

### 4.4 SQLite de desenvolvimento `backend/gasflow.db`
- Renomear exige atualizar `DATABASE_URL` no `.env` local, `conftest.py`
  (comentários) e o default `sqlite:///./gasflow.db` em `config.py`/`connection.py`.
  **Não executado** para não quebrar scripts e testes existentes. Tratar como
  `gasflow_dev_core` no inventário.

## 5. Variáveis de ambiente relevantes

- `DATABASE_URL` — URL completa do banco do backend.
- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` — container Postgres.
- `DATA_DIR`, `WA_DB_PATH` — SQLite do serviço WhatsApp.
- `GASFLOW_PROOF_DIR` — arquivos de comprovante.
- `BAILEYS_AUTH_DIR` — sessão WhatsApp.
- `RATE_LIMIT_REDIS_URL`, `REALTIME_REDIS_URL`, `APPROVAL_QUEUE_REDIS_URL` — Redis.
- `GASFLOW_BACKUP_STATUS_DIR`, `GASFLOW_BACKUP_VERIFY_CMD` — estado/verificação de backup.

## 5.1 Proteção das bases SQLite locais (2026-12-17)

- `backend/gasflow.db` e `whatsapp/data/app.db` estão ignorados pelo Git
  (`.gitignore`/`whatsapp/.gitignore`) e não estão rastreados hoje.
- ACL restringida por `scripts/security/protect-local-data.ps1`: apenas o
  usuário atual, `SYSTEM` e `Administrators`; o grupo local herdado
  `CodexSandboxUsers` deixou de ter leitura. Reversão: `-Restore`.
- **OneDrive:** as bases estão em pasta sincronizada. Não foram movidas nesta
  sessão (preservação). Transição reversível recomendada: com serviço parado,
  copiar com `VACUUM INTO` para pasta local fora do OneDrive, verificar
  `PRAGMA integrity_check`/contagens, apontar `WA_DB_PATH`/`DATABASE_URL`, manter
  a cópia antiga como reversão e só então remover a sincronização.
- **BitLocker:** consulta mostrou `C:` descriptografado/proteção desligada.
  Não ativado (sem plano de recuperação definido) — ação recomendada.
- Evidência completa: `internal/evidencias/02-protecao-bases-locais-2026-12-17.md`.

## 6. Evidências

- `docker-compose.yml`, `docker-compose.prod.yml`, `docker-compose.e2e.yml`,
  `docker-compose.homeserver.yml`, `docker-compose.homeserver.lab.yml`.
- `backend/app/infrastructure/database/connection.py`, `init_db.py`.
- `whatsapp/src/db.ts`, `whatsapp/src/provider/baileys-engine.ts`.
- `desktop/src/main/app-helpers.ts`.
- `backend/tests/conftest.py`, `test_ops01b_homeserver_profile.py`,
  `test_ops01c_lab_pre_homologation.py`.
- Inspeção somente leitura dos SQLite locais em 2026-12-17.
