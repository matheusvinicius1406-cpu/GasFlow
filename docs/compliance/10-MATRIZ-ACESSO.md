# 10 — Matriz de Acesso

**Data:** 2026-12-17
**Fonte:** `backend/app/domain/security/models.py`, `rbac_seed.py`,
`presentation/dependencies.py`, routers e middleware.

## 1. Papéis e permissões (resumo real)

| Ator | Autenticação | Escopo principal | Restrições observadas |
|---|---|---|---|
| ADMIN | JWT + refresh | `admin.*`; usuários, auditoria, backup, settings, service credentials | MFA ausente (S4) |
| MANAGER | JWT + refresh | Recursos operacionais, `user.read`, `settings.read`, `ai.use`, `ai.configure` | Sem `admin.*` |
| OPERATOR | JWT + refresh | Leitura/escrita operacional; **não** executa exclusão LGPD (`customer.*` exige admin/manager) | Export LGPD permitido com `customer.write`; erase não |
| DRIVER | Login mobile + QR pairing | Apenas entregas atribuídas e próprio perfil | Não acessa dados administrativos; escopo `mobile` no token |
| Serviço WhatsApp | `X-GasFlow-Key` / credencial de serviço | Sincronização CRM/mensagens | Sem fallback para JWT |
| Agente | Token de serviço (`printer.agent`) | Impressão | Escopo mínimo |
| Relay | Token de serviço (`driver.relay`) | Telemetria de localização | Escopo mínimo |
| Público | Nenhuma | `/leads`, `/demo-request`, `/public/referral/*`, `/public/tracking/*`, health/discovery | Rate limit, honeypot, token opaco, sem PII no rastreio |

## 2. Controles por objeto (pontos verificados)

| Operação | Regra | Evidência/teste |
|---|---|---|
| Cliente lê só o próprio tenant | filtro `tenant_id` | `test_cross_tenant_isolation.py`, `test_tenant_isolation.py` |
| Entregador só vê entregas atribuídas | checagem `driver_id` do token | `test_delivery_authorization.py`, `driver_self.py` |
| Operador não apaga PII de cliente | `require_permission("customer.*")` | `test_lgpd.py::test_operator_can_export_but_cannot_erase` |
| Rastreio público não vaza outro tenant | token carrega tenant + epoch | `test_public_tracking.py` |
| WebSocket por tenant/driver | autenticação + canal | `test_websocket_tenant_channel.py` |
| Admin isolado por tenant/plataforma | testes dedicados | `test_sec01_admin_tenant_isolation.py`, `test_sec01b_admin_security_closure.py`, `test_sec01c_tenants_platform_scope.py` |
| QR pairing expira/revoga | challenge status/expiração | `test_qr_challenge.py`, `test_qr_challenge_api.py` |
| Serviço não acessa com JWT de usuário | header de serviço obrigatório | `test_service_credentials.py`, `test_sync_batch_auth.py` |
| Público não lista dados | endpoints só criam/consultam o próprio convite | `test_public_signup.py` |

## 3. Contas e segredos

| Credencial | Onde vive | Rotação |
|---|---|---|
| Senha do admin inicial | `ADMIN_PASSWORD` (env) | Troca obrigatória no primeiro acesso (`must_change_password`) |
| JWT de operador/mobile | `OPERATOR_JWT_SECRET`/`MOBILE_JWT_SECRET` ou arquivo | Manual/arquivo no host |
| Chave do WhatsApp (`X-GasFlow-Key`) | env/secret | Rotacionável |
| Credenciais de serviço (`print`, `relay`) | hash no banco, chave no env | `POST /admin/service-credentials/{name}/rotate` |
| Chave de rastreio público | `PUBLIC_TRACKING_SECRET`/arquivo | Trocar invalida links |
| Chaves de IA/PSP | env | Rotação manual |
| Sessão Baileys (`creds.json`) | `BAILEYS_AUTH_DIR` | Desconectar/revogar no WhatsApp |

## 4. Pendências de acesso

1. Aplicar **menor privilégio no banco** (app sem DDL/superusuário) — ver `04`.
2. MFA para ADMIN (`S4`).
3. Revisar se `system_settings` ou `integrations` armazenam segredos em claro
   no banco de negócio; se sim, mover para cofre/env controlado.
4. Definir política de revisão periódica de acessos e desligamento de contas
   (revogar refresh tokens, remover membership, anonimizar dados do ex-usuário
   após prazo).
5. Revisar permissões de `DRIVER` em leitura de cliente/pedido (o documento de
   arquitetura cita leitura de cliente/pedido — confirmar minimização ao
   endereço da entrega).
