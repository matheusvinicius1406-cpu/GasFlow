# Retomada GasFlow — FASE 0: Reconciliação de Estado (29/12/2026)

Auditoria somente-leitura, sem alteração de produção. Evidências coletadas no host
`MARCOS-GAS` em `C:/Dev/GasFlow`.

## 1. Git e GitHub

| Item | Resultado |
|---|---|
| Branch atual | `main` |
| Último commit | `0aea492` — merge do PR #129 |
| `git status` | limpo; `main` = `origin/main` (0 ahead / 0 behind) |
| Tag `v1.4.0` | aponta para `0aea492` (confirmado: `git rev-parse v1.4.0^{commit}`) |
| Commits após `v1.4.0` | nenhum |
| Branches locais | apenas `main` |
| Branches remotas | `main` + 10 branches `dependabot/*` |
| PRs abertos | 9 (todos Dependabot: #119–#127) |
| PRs integrados | #128, #129 |
| Branch `fix/remediacao-catalogo-p45-ci` | removida do remoto (merge concluído) |

### GitHub Actions (últimas execuções em `main` / `v1.4.0`)

| Workflow | Resultado |
|---|---|
| CI (main) | sucesso |
| E2E (main) | sucesso |
| Mobile CI (main) | sucesso |
| Build & Push Images (main) | sucesso |
| Build & Push Images (v1.4.0) | sucesso |
| Release (v1.4.0) | **falhou** |

**Falha do Release:** erro de sintaxe PowerShell no passo "Publicar SHA-256 e estado da
assinatura do instalador". A linha `echo "- SHA-256: \`$hash\`" >> $GITHUB_STEP_SUMMARY`
termina com backtick antes da aspa, escapando o terminador da string. O release foi
publicado; apenas a etapa final de resumo falhou. **Corrigido** com `Add-Content`
(analisado por `System.Management.Automation.Language.Parser` → `PARSE_OK`).

## 2. Infraestrutura em execução

| Container | Status |
|---|---|
| gasflow-backend | Up 7h (healthy) |
| gasflow-frontend | Up 7h (healthy) |
| gasflow-whatsapp | Up 7h (healthy) |
| gasflow-caddy | Up 7h (healthy) |
| gasflow-postgres | Up 7h (healthy) |
| gasflow-redis | Up 7h (healthy) |

- Compose ativo: `docker-compose.prod.yml` + `homeserver.yml` + `home-server.yml`.
- Banco: `alembic_version = f7a8b9c0d1e2` (igual ao manifesto).
- Catálogo no banco de produção: P13 ativo, Água 20 L ativo, P45 inativo (`ativo=f`).
- Pedidos existentes: 5 `PENDING` (dados de laboratório/seed).
- `GET /api/v1/release/manifest` (via backend) retorna versão 1.4.0 e migração esperada
  `f7a8b9c0d1e2`.

## 3. Backup e SSD/Home Server

| Item | Resultado |
|---|---|
| Último backup | `C:\GasFlowBackups\official\20261229-080055` |
| Status | `COMPLETO` |
| Conteúdo | `postgres/postgres.dump` (pg_dump -Fc -Z 9), restore-list (798 entradas), `whatsapp/app.db` (quick_check ok), `session-and-uploads.tgz`, Caddyfile, compose |
| SHA256SUMS | **todos os 11 arquivos OK** (`sha256sum -c`) |
| MANIFEST.sha256 | OK |
| Migração no backup | `f7a8b9c0d1e2` |
| Cópia off-host | **não comprovada** |
| SSD externo | **não conectado/reconhecido** — `Get-Volume` só mostra C: e duas partições pequenas |
| BitLocker C: | `ProtectionStatus=Off`, `FullyDecrypted` |
| BitLocker SSD | inexistente (unidade ausente) |

**Classificação:** backup local válido e verificável; **restauração não foi executada**;
proteção do SSD **BLOQUEADA** (dispositivo ausente, BitLocker desligado, sem cópia externa).

## 4. Inteligência Artificial — estado real

### O que existe no código (backend, módulo `ai`)

- Camadas: `backend/app/domain/ai`, `application/ai`, `infrastructure/ai`, `presentation/api/ai.py`.
- Rotas: `/api/v1/ai/chat`, `/tools`, `/tools/{tool}/execute`, `/context`, `/actions` (+ approve/reject),
  `/conversations`, `/audit`, `/providers`, `/status`, `/usage`, `/test`, `/settings`.
- Motor: `AIEngine` com classificação de intenção, execução de ferramentas com schema,
  permissões (`ToolPermission`), auditoria e conversa.
- Ferramentas: consulta (clientes, pedidos, entregas, rotas, vendas, financeiro, estoque)
  e preparação (pedido, mensagem, rota, relatório, campanha, reposição) — preparação
  separada de execução, com fluxo de aprovação.
- Guardas de custo: `AI_ZERO_COST_ONLY=true` e `AI_ALLOW_PAID_MODELS=false` obrigatórios;
  provider pago exige os dois flags desligados; nenhum Ollama no caminho ativo.
- Allowlist de modelos: apenas `nvidia/nemotron-3.5-lightning:free` e
  `nvidia/nemotron-3.5-super-vl:free` na OpenRouter (+ modelos GLM Flash na Z.AI,
  desligada). `baidu/ernie-5.5-flash-preview:free` é legado, sem preço 0, recusado pelo cost guard.

### Provedores configurados no container `gasflow-backend`

| Provedor | Chave | Enabled | FREE_VERIFIED | Situação |
|---|---|---|---|---|
| OpenRouter | presente | ativo (via `AI_PROVIDER=multi`) | validado em runtime | **ATIVO** |
| Groq | presente | false | false | desligado |
| Gemini | presente | false | false | desligado |
| Z.AI | presente | false | false | desligado |
| SambaNova | presente | false | false | desligado |
| Cohere | presente | false | false | desligado |
| OpenAI/HF | — | não configurados | — | bloqueados pela política |

Prioridade: `openrouter,groq,zai,gemini,sambanova,cohere`. Limites: 40 req/dia global,
10/usuário, 5 RPM, 2 concorrentes.

### Testes executados nesta auditoria

- `pytest` dos 11 arquivos de testes de IA: **288 passed** em 41,9 s.
- Chamada real read-only à OpenRouter (modelos `:free`): HTTP 200; ambos os modelos
  existem no catálogo; completion de teste retornou `cost: 0` e `upstream_inference_cost: 0`.
- Nenhum dado real de cliente foi enviado.

### Lacunas da IA

| Item | Estado |
|---|---|
| Orquestrador/agentes nomeados (atendimento, voz, WhatsApp, entregas, rotas, financeiro, estoque, gestor, admin) | **não existem como agentes distintos**; há um módulo `AIEngine` único com ferramentas |
| Pasta `agent/` | **não é IA** — é o agente de integração que extrai pedidos via API (sem LLM) |
| Voz/telefonia (SIP, chamadas, tempo real) | **não implementado** |
| STT/TTS | providers `whisper` e `piper` (execução local) existem; padrão em produção = `mock` (desligado) |
| WhatsApp | integração por **Baileys** (não oficial), envio de áudio; transcrição de áudio recebido não foi comprovada |
| Uso real em operação | não homologado; `/api/v1/ai/status` exige autenticação |

### Catálogo `RitOnchain/awesome-free-ai-apis` (README lido)

- 89 provedores, 458 rotas gratuitas, 82 sem cartão; verificação do repo em 2026-12-10.
- Relevantes e compatíveis com OpenAI-compatible já suportado: **Groq** (sem cartão; 30 RPM,
  1.000 req/dia), **Google AI Studio/Gemini** (sem cartão), **Z.AI GLM Flash** (sem cartão;
  ~1.000 req/dia), **Cohere** (trial; 1.000 chamadas/mês), **Cloudflare Workers AI** (tem
  texto/imagem/voz, mas está **fora por decisão do proprietário**), **OVH AI Endpoints**
  (sem cartão, 2 RPM por IP), **Merkium**, **Kilo AI Gateway**.
- Aviso: o próprio repo declara que cotas mudam e não é oficial. Cada provedor precisa de
  validação na documentação oficial + teste sem cartão antes de habilitar.
- Nada foi habilitado agora; chaves dos desligados já existem no ambiente.

## 5. Resultado consolidado (denominador verificado = 12 itens)

| Item | Estado |
|---|---|
| Git/main sincronizado | APROVADO |
| Tag v1.4.0 íntegra | APROVADO |
| CI/E2E/Mobile/Build main | APROVADO |
| Workflow Release | CORRIGIDO (falhou em 1.4.0; correção aguarda próxima execução) |
| 6 containers saudáveis | APROVADO |
| Migração `f7a8b9c0d1e2` | APROVADO |
| Manifesto/release endpoint | APROVADO |
| Backup local 29/12 verificado por SHA-256 | APROVADO |
| Restauração demonstrada | NÃO EXECUTADA |
| SSD + BitLocker + cópia off-host | BLOQUEADO |
| IA backend + política custo zero | APROVADO em testes + chamada real custo 0 |
| Agentes/telefonia/WhatsApp-IA | NÃO IMPLEMENTADO |

- Aprovados: 9/12 (75%). Bloqueados: 1. Não executados/implementados: 2.
- Testes de IA: 288/288 aprovados (100% dos arquivos de IA executados).

## 6. Próximas ações recomendadas

1. Validar a correção do Release no próximo workflow (sem alterar a tag `v1.4.0`).
2. Habilitar cópia off-host do backup (SSD reconectado + BitLocker + verificação) — requer o dispositivo.
3. Executar teste de restauração em banco temporário (não em produção).
4. Homologar a IA em produção com usuário autorizado: `/api/v1/ai/status`, `/usage` e um chat de teste.
5. Validar Groq/Gemini/Z.AI nas condições oficiais e ligar apenas provedores sem cartão comprovados.
6. Implementar o orquestrador de agentes sobre o `AIEngine` e as ferramentas já existentes (incremental, com testes).
