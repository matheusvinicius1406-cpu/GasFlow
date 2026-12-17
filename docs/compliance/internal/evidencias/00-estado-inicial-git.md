# 00 — Estado inicial do Git (preservação)

**Data:** 2026-12-17
**Repositório:** `GasFlow/` (branch `main`, último commit `37ea792`)
**Regra:** nenhum commit, push, reset, clean, branch excluída ou banco apagado.

## Alterações que já existiam antes desta missão

Arquivos modificados/novos no `git status` inicial (pré-missão):

```
 M backend/app/domain/events/event_bus.py
M  backend/app/infrastructure/ai/models.py
 M backend/app/infrastructure/realtime/websocket.py
MM backend/app/infrastructure/repositories/auth_model.py
M  backend/app/infrastructure/repositories/client_model.py
M  backend/app/infrastructure/repositories/coupon_model.py
 M backend/app/infrastructure/repositories/delivery_persistence_model.py
 M backend/app/infrastructure/repositories/delivery_persistence_repository.py
M  backend/app/infrastructure/repositories/purchase_note_model.py
M  backend/app/infrastructure/repositories/whatsapp_model.py
 M backend/app/presentation/api/logistics/delivery_ops.py
M  backend/tests/test_init_db_dialect_selection.py
M  backend/tests/test_provider_benchmark.py
 M backend/tests/test_realtime.py
M  deploy/home-server/install-lan-ip-task.ps1
M  deploy/home-server/refresh-lan-ip.ps1
M  docker-compose.homeserver.lab.yml
M  frontend/package-lock.json
 M frontend/src/App.tsx
 M frontend/src/components/layout/nav.tsx
 M frontend/src/components/map/DriverMap.tsx
 M frontend/src/lib/api/client.ts
 M frontend/src/lib/api/hooks.ts
 M frontend/src/lib/realtime.test.ts
 M frontend/src/lib/realtime.ts
M  mobile/package-lock.json
M  whatsapp/package-lock.json
?? backend/app/application/dispatch/center_service.py
?? backend/migrations/versions/a9d4e2f7c1b0_delivery_priority.py
?? backend/tests/test_dispatch_center.py
```

Essas alterações **não foram criadas nem revertidas** por esta missão.
As alterações desta missão estão listadas em
`01-alteracoes-2026-12-17.md`.

## Dados locais encontrados (não apagados)

| Arquivo | Tamanho | Observação |
|---|---|---|
| `gasflow.db` (raiz) | 0 bytes | vazio |
| `backend/gasflow.db` | ~5 MB | 83 tabelas; 8.585 clientes; 1 admin |
| `desktop/data/app.db` | ~112 KB | 13 tabelas WhatsApp; 0 contatos |
| `whatsapp/data/app.db` | ~2,3 MB | 13 tabelas; 8.590 contatos |

Não há `.git` na pasta pai do workspace; o repositório fica em `GasFlow/`.
