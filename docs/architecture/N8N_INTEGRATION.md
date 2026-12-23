# GASFLOW — Integração n8n (Orquestração de Automações)

**Data:** 23/12/2026
**Estado:** configuração e workflows **preparados e validados estaticamente**;
**não implantados** no Home Server (aguarda autorização + janela + backup).
**Regra central:** o FastAPI continua sendo a autoridade das regras de negócio,
estoque e financeiro; o n8n apenas **orquestra** leituras e notificações. O
PostgreSQL do GasFlow continua sendo a fonte de verdade.

---

## 1. Arquitetura

```
┌──────────────────────────── Home Server ────────────────────────────┐
│  Stack oficial (gasflow-home-server)                                │
│  caddy → frontend → backend(FastAPI) → postgres/redis              │
│                          ▲                                          │
│                          │ HTTP interno (rede gasflow_internal)    │
│  ┌───────────────────────┴───────────────────────────────┐         │
│  │ Stack n8n (docker-compose.n8n.yml, opcional)           │         │
│  │  n8n (127.0.0.1:5678, só local/SSH/VPN)                │         │
│  │   └── n8n-postgres (banco próprio, isolado)            │         │
│  └────────────────────────────────────────────────────────┘         │
│  Operador acessa n8n via SSH tunnel/VPN (nunca pela internet)       │
└──────────────────────────────────────────────────────────────────────┘
```

- **Não há alteração no stack oficial** (`docker-compose.prod.yml` e overlays
  permanecem iguais; orçamento de memória do core preservado).
- O n8n roda em arquivo compose **separado** (`docker-compose.n8n.yml`), com
  banco PostgreSQL próprio (`gasflow-n8n-postgres`) e volume próprio.
- O n8n entra na rede interna existente `gasflow-home-server_internal` para
  chamar `http://backend:8000/*` e `http://whatsapp:3000/*` sem publicar
  portas. A rede do banco do n8n é `internal: true`.
- O painel administrativo do n8n fica vinculado a `127.0.0.1:5678` no host;
  exposição pública exigiria decisão explícita e proxy autenticado.

### Decisões de integração

| Tema | Decisão |
|---|---|
| Quem manda nas regras | Backend FastAPI (sem escrita direta no banco do GasFlow) |
| Como o n8n obtém dados | **Pull** via API interna autenticada (HTTP Request + credencial) |
| Por que não webhook público | Evita expor endpoint novo; pode ser evoluído depois com assinatura HMAC |
| Credenciais | Salvas no n8n, cifradas com `N8N_ENCRYPTION_KEY`; workflows exportados não contêm segredo |
| Efeitos externos | Devem ser idempotentes; o n8n não confirma pagamento nem altera valores/estoque |
| Falha do n8n | Não corrompe pedidos/estoque: só leitura e notificação; nenhum workflow grava no GasFlow |

---

## 2. Arquivos entregues

| Arquivo | Papel |
|---|---|
| `docker-compose.n8n.yml` | Stack n8n + PostgreSQL próprio, rede interna, limites e healthcheck |
| `.env.n8n.example` | Exemplo de variáveis (placeholders `CHANGE_ME_*`); `.env.n8n` real é ignorado pelo Git |
| `automations/n8n/workflows/01-service-health-alert.json` | A cada 5 min: `GET /ready` → alerta se backend não estiver pronto |
| `automations/n8n/workflows/02-low-stock-alert.json` | Diário 07:00: `GET /inventory/?stock_status=LOW_STOCK` → alerta de estoque baixo |
| `automations/n8n/workflows/03-daily-operations-digest.json` | Diário 20:00: `GET /dashboard` → resumo operacional |
| `backend/tests/test_n8n_integration.py` | Testes estáticos: compose, versão pinada, exposição, segredos, workflows, docs |
| `backend/.venv-ci` (ambiente local) | Execução dos testes e ruff |

Workflows são exportados com `"active": false` (precisam de revisão e ativação
manual depois de configurar credenciais/SMTP).

---

## 3. Workflows e contratos de API usados

Todos usam a API interna do backend na rede Docker (`http://backend:8000`):

| Workflow | Endpoint | Auth | Saída |
|---|---|---|---|
| Saúde do backend | `GET /ready` (sem auth) | — | Alerta SMTP se HTTP ≠ 200 ou `status != "ready"` |
| Estoque baixo | `GET /inventory/?stock_status=LOW_STOCK` | Header Auth (`X-GasFlow-Key` ou `Authorization: Bearer`) | Alerta SMTP com `product_codigo`, `available_quantity`, `quantity`, `minimum_quantity` |
| Resumo diário | `GET /dashboard` | Header Auth | Resumo SMTP de pedidos, financeiro e alertas |

- `GET /health` = liveness (sempre 200 se o processo respondeu); `GET /ready` =
  readiness (503 se banco/Redis crítico falhar). O workflow de saúde usa
  `/ready` por representar a capacidade real de atender.
- Respostas seguem os schemas atuais do backend (`InventoryListResponse`,
  dashboard consolidado). Nenhum campo novo foi criado.
- Credenciais referenciadas por **nome**, não por valor:
  - `GasFlow API Token` (HTTP Header Auth) — criar em n8n → Credentials;
  - `GasFlow Operator SMTP` (SMTP) — criar em n8n → Credentials;
  - destinatário/remetente `CHANGE_ME_*` nos nós de e-mail — substituir na
    importação por endereços reais do proprietário.
- Nenhum workflow contém token, senha, chave ou webhook público (testes
  garantem isso).

### Automações úteis mapeadas (backlog, não implementadas)

| Ideia | Viabilidade | Observação |
|---|---|---|
| Alerta de falha de integração/Agent | Média | Exige endpoint/consulta de status de importações; fazer após credencial real |
| Acompanhamento de entregas | Média | Consultar `/dashboard`/entregas; notificação depende de canal definido |
| Conciliação financeira | Baixa | Efeito financeiro é proibido no n8n; apenas relatório read-only |
| Notificação de pedidos via WhatsApp | Média | Canal oficial é o serviço WhatsApp/Baileys já existente; n8n só dispara após pareamento homologado |
| Lembretes/tarefas administrativas | Alta | Agendamento simples, sem escrita no GasFlow |
| Alertas de saúde dos serviços | **Implementado (template)** | `01-service-health-alert.json` |

Regra: não criar automação redundante com o que o backend/WhatsApp já faz.

---

## 4. Implantação (quando autorizada)

Pré-requisitos: autorização explícita do proprietário, stack oficial saudável,
backup do PostgreSQL oficial (o n8n não altera o banco do GasFlow, mas o
procedimento padrão é manter backup), janela de manutenção e acesso local ao
Home Server.

```bash
# 1) Preparar segredos (nunca commitar)
cp .env.n8n.example .env.n8n
# editar .env.n8n: senha forte e N8N_ENCRYPTION_KEY=$(openssl rand -hex 32)

# 2) Validar a configuração sem subir nada
docker compose -f docker-compose.n8n.yml --env-file .env.n8n.example config

# 3) Subir a stack n8n (o stack oficial precisa estar no ar)
docker compose -f docker-compose.n8n.yml --env-file .env.n8n up -d

# 4) Conferir saúde
docker ps --filter name=gasflow-n8n
docker logs --tail 100 gasflow-n8n

# 5) Acessar o painel localmente (SSH tunnel/VPN):
ssh -L 5678:127.0.0.1:5678 <usuario>@<home-server>
# abrir http://127.0.0.1:5678 e criar a conta proprietária do n8n
```

Depois de criar o proprietário:
1. Criar as credenciais `GasFlow API Token` (header) e `GasFlow Operator SMTP`
   no n8n.
2. Importar os 3 workflows de `automations/n8n/workflows/`.
3. Substituir `CHANGE_ME_OPERATOR_EMAIL` e `CHANGE_ME_FROM_EMAIL`.
4. Testar manualmente cada workflow (executar uma vez) e só então ativar.

> **Nunca** usar `latest`/`stable` no n8n. A imagem está fixada em `3.7.4`
> (stable de 23/12/2026). Atualizar é troca consciente de versão + backup.

---

## 5. Segurança

- Painel n8n apenas em `127.0.0.1:5678` (não exposto pelo Caddy/nginx; sem
  porta pública). Acesso remoto por túnel SSH/VPN.
- `N8N_ENCRYPTION_KEY` obrigatória no compose (`${...:?}`); guardar copiada em
  cofre separado — perdê-la torna credenciais salvas indecifráveis.
- `N8N_BLOCK_ENV_ACCESS_IN_NODE=true`: workflows não leem variáveis de ambiente
  do processo n8n.
- `N8N_DIAGNOSTICS_ENABLED=false`, `N8N_VERSION_NOTIFICATIONS_ENABLED=false`.
- `no-new-privileges`, sem socket do Docker, sem modo privileged.
- Banco do n8n isolado (rede `n8n_internal`, `internal: true`) e separado do
  PostgreSQL do GasFlow.
- Segredos reais apenas em `.env.n8n` (ignorado pelo Git); workflows sem
  segredos; testes bloqueiam segredos e webhooks públicos.
- n8n **não** recebe permissão de escrita: os workflows usam somente GET.
- Nenhuma confirmação de pagamento, alteração de valor, estoque ou entrega é
  executada pelo n8n.

---

## 6. Backup e restauração

O que precisa de backup (independente do backup oficial do GasFlow):
- banco `n8n` (`gasflow-n8n-postgres`): workflows, credenciais cifradas,
  histórico de execuções;
- volume `gasflow-n8n_data` (`/home/node/.n8n`, contém configuração/arquivos);
- `.env.n8n` (guarda `N8N_ENCRYPTION_KEY` e senha do banco) em cofre separado.

Backup lógico (exemplo, executar na janela autorizada):

```bash
docker exec gasflow-n8n-postgres pg_dump -U n8n n8n | gzip > n8n-$(date +%F).sql.gz
docker run --rm -v gasflow-n8n_data:/data alpine tar czf - -C /data . > n8n-data-$(date +%F).tar.gz
```

Restauração (ambiente limpo):

```bash
gunzip -c n8n-AAAAMMDD.sql.gz | docker exec -i gasflow-n8n-postgres psql -U n8n -d n8n
docker run --rm -v gasflow-n8n_data:/data -i alpine tar xzf - -C /data < n8n-data-AAAAMMDD.tar.gz
# usar o MESMO .env.n8n (mesma N8N_ENCRYPTION_KEY) e subir o compose
```

Teste de restauração deve ser feito em ambiente descartável, nunca sobre dados
reais em produção, antes de confiar no backup.

---

## 7. Runbook de operação

| Situação | Ação |
|---|---|
| Ver saúde | `docker ps --filter name=gasflow-n8n`; `curl -s http://127.0.0.1:5678/healthz` |
| Ver logs | `docker logs --tail 200 gasflow-n8n` e `... gasflow-n8n-postgres` |
| Reiniciar n8n | `docker compose -f docker-compose.n8n.yml --env-file .env.n8n restart n8n` |
| Parar sem perder dados | `docker compose -f docker-compose.n8n.yml --env-file .env.n8n down` (volumes preservados) |
| Atualizar versão | Fixar nova versão em `N8N_VERSION`, backup antes, `pull`, `up -d`, validar `/healthz` e executar workflows de teste |
| Workflow falhando | Ver Execution no painel; conferir credencial expirada/SMTP; nunca gravar direto no banco |
| Perda da chave | Sem `N8N_ENCRYPTION_KEY` correta, credenciais salvas não podem ser decifradas; recriar credenciais |
| Disco | Volumes com retenção de execuções do n8n: monitorar e configurar poda de execuções no painel |

---

## 8. Limitações e estado real

| Item | Estado |
|---|---|
| Compose n8n + exemplo de env | **IMPLEMENTADO** (arquivo criado; `docker compose config` validado) |
| Workflows exportáveis sem segredos | **IMPLEMENTADO** (3 templates inativos) |
| Testes de integração estáticos | **IMPLEMENTADO** (`test_n8n_integration.py`) |
| Documentação e runbook | **IMPLEMENTADO** |
| Implantado no Home Server | **NÃO** (aguarda autorização, backup e janela) |
| Workflows executados contra dados reais | **NÃO** (precisam de credenciais/SMTP reais e ativação manual) |
| Webhook de saída do GasFlow para o n8n | **NÃO** — evolução futura; hoje é pull autenticado |
| Custo zero | Sim (software open source self-hosted; sem licença; consome recursos do Home Server) |
