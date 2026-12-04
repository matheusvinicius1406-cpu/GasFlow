# GasFlow AI — Fase 1: Relatório de Evidências (Núcleo OpenRouter)

- **Data da validação:** 2026-12-03
- **Worktree:** `GasFlow-f8`
- **Branch / HEAD:** `feat/f8-home-server-ui` / `0c69834775ad942e0f820f74a31c339481e7e840`
- **Estado inicial:** 20 arquivos já modificados + 28 não rastreados de outros módulos, preservados.
- **Conclusão desta fase:** **implementado e testado com mocks**. Homologação real contra a OpenRouter **não realizada** (sem `OPENROUTER_API_KEY` no ambiente). Nada foi implantado em produção.

---

## 1. O que foi verificado

| Item | Resultado |
|---|---|
| Arquivos da Fase 1 presentes | Sim |
| Código duplicado/incompleto | Não encontrado |
| Provider integrado ao factory existente | Sim (`AI_PROVIDER=openrouter`) |
| Migração encadeada | `a1b2c3d4e5f7` → após `b9c7d5e3f1a2` |
| Testes novos | 29 aprovados |
| Testes anteriores de IA | 104 aprovados |
| Subtotal Fase 1 + legado | **133 aprovados, 0 falhas** |
| Ruff nos arquivos alterados | limpo |
| Importação do app | OK |
| Rotas registradas | `/ai/*` e `/api/v1/ai/*` |

## 2. Componentes implementados

| Componente | Arquivo | Função |
|---|---|---|
| Política de modelos | `backend/app/domain/ai/model_policy.py` | allowlist dos dois modelos, tiers, regras de roteamento |
| Roteador determinístico | `backend/app/application/ai/model_router.py` | heurística local sem gastar chamada |
| Catálogo/preço | `backend/app/application/ai/model_catalog.py` | exige preço 0 nos metadados, cache 6h, fail-closed |
| Privacy Guard | `backend/app/application/ai/privacy_guard.py` | PII, redaction, bloqueio de resíduo |
| Cotas | `backend/app/application/ai/quota_service.py` | global/dia, usuário/dia, RPM, concorrência, circuit breaker |
| Contexto de request | `backend/app/application/ai/request_context.py` | identidade por ContextVar |
| Cliente OpenRouter | `backend/app/infrastructure/ai/openrouter_client.py` | HTTP síncrono, mapeamento de erros |
| Provider OpenRouter | `backend/app/infrastructure/ai/openrouter_provider.py` | rota → preço → privacidade → cota → chamada → validação |

Persistência: `ai_usage_events` (migração `a1b2c3d4e5f7_ai_usage_events.py`).

## 3. Arquivos modificados

- `.env.example` — variáveis OpenRouter/cotas.
- `backend/app/core/config.py` — configuração da Fase 1.
- `backend/app/application/ai/provider_factory.py` — branch `openrouter` + `is_openrouter_healthy`.
- `backend/app/infrastructure/ai/models.py` — `AIUsageEventModel`.
- `backend/app/infrastructure/database/init_db.py` — import do modelo.
- `backend/app/presentation/api/ai.py` — `/ai/usage`, status/settings cientes de OpenRouter, binding de identidade.

## 4. Garantias de custo zero implementadas

1. Allowlist fechada em código (`ALLOWED_FREE_MODELS`).
2. Preço de entrada e saída precisa ser exatamente `0` nos metadados oficiais.
3. Metadados ausentes/inválidos ⇒ modelo bloqueado (fail-closed).
4. `AI_ZERO_COST_ONLY=false` ou `AI_ALLOW_PAID_MODELS=true` ⇒ factory devolve `NullProvider`.
5. Resposta com `cost > 0` ⇒ erro `AI_PAID_USAGE_DETECTED` e chamada descartada.
6. Modelo retornado diferente do solicitado ⇒ `AI_MODEL_MISMATCH`.
7. Sem retry automático em 429; sem fallback pago.
8. Cota interna 40/dia global, 10/dia por usuário, 5 RPM, 2 simultâneas.

## 5. Verificação dos identificadores

Consulta à API pública da OpenRouter (2026-12-03):

- `baidu/ernie-5.5-flash-preview:free` — existe, `pricing.prompt=0`, `pricing.completion=0`, modalidade `text`.
- `nvidia/nemotron-3.5-super-vl:free` — existe, preço 0, modalidades `text,image,video`.

A validação **em runtime** (chamada real autenticada) continua pendente.

## 6. Testes executados (saída real)

```
tests/test_ai_openrouter_core.py .............................  [100%]
29 passed

tests/test_ai_provider.py + test_ai.py + test_ai_providers.py + test_ai_referral_tools.py
104 passed
```

Coberturas relevantes: allowlist, preço pago/missing, roteamento rápido/avançado/visão, redaction de CPF/telefone/endereço, bloqueio com redaction desligada, cota por usuário/global, tentativas falhas consumindo cota, idempotência do snapshot, circuit breaker, sucesso, PII antes do envio, bloqueio de privacidade, preço não verificado, 429, mismatch de modelo, custo positivo, ausência de chave, factory com travas de custo.

## 7. Homologação real — PENDENTE

| Requisito | Estado |
|---|---|
| `OPENROUTER_API_KEY` no ambiente local | **ausente** (verificado sem imprimir valor) |
| Chave em arquivo versionado | não |
| Conexão real ERNIE | não executada |
| Conexão real Nemotron | não executada |
| Latência real | não medida |
| Consumo real de cota | não medido |

Nenhuma nota de homologação real é atribuída. Para executar: configurar a chave
**apenas no Home Server**, `AI_ENABLED=true`, `AI_PROVIDER=openrouter`, e rodar
o teste de conexão pela rota `/ai/test` com um usuário `ai.use`.

## 8. Limitações conhecidas

- Redaction cobre identificadores estruturados e rótulos; **nomes em texto livre
  e referências indiretas podem escapar**. Não é anonimização garantida.
- Concorrência é limitada por processo; RPM/diário são conferidos no banco.
- O timeout é aplicado no cliente HTTP; não há cancelamento do lado do provedor.
- O catálogo depende de `GET /models`; sem rede, a IA fica indisponível (por design).
- `ai_usage_events` cresce sem rotina de expurgo — retenção entra na Fase 9/10.
- Já existiam múltiplos heads Alembic (`d2_003`); esta fase não os unificou.

## 9. Ativação e rollback

Ativação (quando autorizada, no servidor):

```env
AI_ENABLED=true
AI_PROVIDER=openrouter
AI_ZERO_COST_ONLY=true
AI_ALLOW_PAID_MODELS=false
OPENROUTER_API_KEY=<somente no env do servidor>
```

Rollback: `AI_PROVIDER=mock` (ou `AI_ENABLED=false`) e redeploy do backend.
Nenhuma migração precisa ser revertida para desligar a IA; as tabelas são
aditivas.
