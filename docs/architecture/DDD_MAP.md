# GasFlow — Mapa DDD do Backend (estado real em 27/11/2026)

> Auditoria baseada no código de `backend/app` na branch `campaign/m2-global-50pct`
> (consolidada em `main`). Este documento descreve o que existe, não o que
> gostaríamos que existisse.

## 1. Estrutura real

O backend é organizado **por camada primeiro** e por assunto dentro de cada camada:

```text
backend/app/
  api/v1/router.py        # agregador de rotas
  presentation/           # camada HTTP: api/, schemas/, middleware/, dependencies.py
  application/            # serviços de aplicação por assunto (order, delivery, financial, ...)
  domain/                 # entidades, value objects e serviços de domínio por assunto
  infrastructure/         # repositories/ (SQLAlchemy), database/, whatsapp/, pdf/, routing/, ...
  core/                   # cross-cutting: config, logging, metrics, rate limit, security headers
  main.py                 # bootstrap FastAPI
```

Não existe a estrutura `modules/<context>/{domain,application,infrastructure,presentation}`.
A migração para esse formato é possível, mas é um refactor de grande porte e **não**
foi executada nesta rodada (ver §5).

## 2. Bounded contexts presentes

| Contexto | `domain/` | `application/` | `presentation/api/` |
|---|---|---|---|
| Identity / Security | `security` | `security` | `core/auth.py`, `core/admin.py` |
| Customers (CRM) | `client`, `segmentation` | `client`, `contacts`, `segmentation`, `lgpd` | `clients.py`, `clients_extras.py` |
| Catalog | `product`, `coupon`, `purchase` | `product`, `coupon`, `purchase` | `catalog/` |
| Inventory | `inventory`, `reorder` | `inventory`, `reorder` | `catalog/inventory.py` |
| Orders | `order`, `order_item` | `order` | `orders*.py` |
| Deliveries / Logistics | `delivery`, `routing`, `tracking` | `delivery`, `dispatch`, `routing`, `tracking` | `delivery*.py`, `routing*.py` |
| Finance | `financial`, `payment` | `financial` | `financial*.py`, `payments*.py` |
| WhatsApp / Communication | `whatsapp`, `whatsapp_provider`, `whatsapp_automation`, `communication` | idem | `whatsapp*.py`, `communication.py` |
| Automation / Events | `automation`, `events` | `automation` | `automation.py` |
| AI | `ai`, `audio` | `ai`, `audio` | `ai.py`, `audio.py` |
| Printing | — | `printing` | `printing*.py` |
| Reports | — | `reports` | `reports*.py` |
| System / Settings | `settings` | `settings`, `integrations`, `qr` | `core/` |

## 3. Regras de dependência — verificação

| Regra | Resultado | Evidência |
|---|---|---|
| `domain` não importa `application` | ✅ 0 arquivos | `grep -rlE 'from app\.application' domain` |
| `domain` não importa `infrastructure`/`fastapi`/`sqlalchemy` | ⚠️ 1 arquivo | `domain/payment/service.py:53,58,63,589` — imports tardios de `SQLAlchemy*Repository` e `engine` |
| `application` não importa `infrastructure` | ⚠️ 37 arquivos | serviços instanciam repositórios SQLAlchemy diretamente |
| `presentation` não importa `infrastructure` | ⚠️ 38 arquivos | handlers de API abrem repositórios/sessões direto |
| Sem duplicação de entidades de domínio | ⚠️ 12 nomes duplicados | ver §4 |
| Sem import circular entre domínios | ⚠️ acoplamento | `domain/delivery` é importado por 13 módulos; `financial` por 6 |

## 4. Entidades duplicadas no domínio

| Classe | Definições |
|---|---|
| `OrderItem` | `domain/order_item/entity.py`, `domain/delivery/dispatch_engine.py` |
| `Payment` | `domain/payment/models.py`, `domain/financial/payment.py` |
| `WhatsAppMessage` | `domain/whatsapp/entity.py`, `domain/whatsapp/message.py`, `domain/whatsapp_provider/models.py` |
| `Conversation` | `domain/whatsapp/conversation.py`, `domain/ai/conversation.py` |
| `DomainEvent` | `domain/events/event_bus.py`, `domain/automation/events.py` |
| `PaymentMethod` / `PaymentStatus` | `domain/payment/models.py`, `domain/financial/payment.py` |
| `RoutingProvider` | `domain/routing/*`, `domain/delivery/*` |

Cada duplicata precisa de um dono único (contexto canônico) e importação a partir
dele. **Não foi feito nesta rodada**: exige análise de uso e migração de dados/schemas,
e o risco de quebrar contratos é alto para uma tarefa mecânica.

## 5. Plano de migração gradual (não executado)

1. **Congelar contratos**: garantir suíte verde antes de mover qualquer arquivo.
2. **Extrair `shared/`**: `core/` (config, logging, metrics) + value objects comuns.
3. **Mover por contexto**, um por commit, mantendo shims de reexportação
   (`from app.modules.deliveries.domain.x import Y`) para não quebrar imports antigos.
4. **Inverter dependências** onde há valor real: `application` passa a depender de
   protocolos de repositório, não das classes SQLAlchemy.
5. Remover shims só depois de zerar imports legados e rodar a suíte completa.

Passo 1 é pré-requisito de todos os outros. Sem suíte verde e sem tempo dedicado,
mover 1.300+ arquivos é risco de perda de trabalho, não organização.

## 6. Frontend / Desktop / Driver App

- `frontend/src/features/` — já organizado por feature (bom).
- `desktop/src/` — main/preload/renderer separados.
- `mobile/src/` — React Native com telas, lógica e testes próprios.

Nenhum desses projetos foi reorganizado nesta rodada; a estrutura existente já
segue o critério "por funcionalidade" pedido na missão.
