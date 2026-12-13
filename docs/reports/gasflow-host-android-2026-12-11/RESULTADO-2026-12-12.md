# GasFlow — Execução 2026-12-12 (Home Server + fluxo real + correções)

> Continuação da missão iniciada em 11/12. Este relatório substitui apenas o
> *status* da retomada; as evidências de 11/12 permanecem intactas em
> `docs/reports/gasflow-host-android-2026-12-11/`.
>
> Nada foi commitado, enviado ao remoto, resetado ou removido. Windows/WSL **não
> foram reiniciados**. Nenhuma otimização do optimizerDuck foi aplicada.

## 1. Resultado em uma frase

O Home Server containerizado (`gasflow-hs-lab`) voltou a operar — backend
`Up (healthy)` publicado em `0.0.0.0:8090` e frontend `Up (healthy)` em
`127.0.0.1:8088` / `0.0.0.0:8089` — e o **fluxo real de entrega foi concluído
contra esse stack** (login → lista → iniciar → chegar → concluir → replay
idempotente), com conferência no PostgreSQL: status `DELIVERED`, `version=5`,
**um único** movimento de estoque (`SALE`, −2 cheios / +2 vazios) e replay sem
duplicar movimento. Duas correções reais de código foram aplicadas e cobertas
por testes (297/297 no app). O emulador Android em Docker **não** foi iniciado:
o `docker pull` da imagem `budtmo/docker-android:emulator_12.0` foi interrompido
repetidamente pela instabilidade do host — item segue **bloqueado**, não
aprovado.

## 2. O que foi executado (com evidência)

### 2.1 Home Server — recuperação

| Passo | Resultado | Evidência |
|---|---|---|
| `docker restart` backend (após timeouts de Redis no rate limit) | `Up (healthy)` | `docker ps` (log desta sessão) |
| Overlay `GasFlow-integration/docker-compose.homolog-exec.yml` (`!override` de portas) | backend `0.0.0.0:8090->8000`, frontend `127.0.0.1:8088->80` + `0.0.0.0:8089->80` | `docker ps` |
| `GET http://127.0.0.1:8090/health` | **200** (71 bytes) | execução desta sessão |
| `GET http://127.0.0.1:8090/ready` | **200** (97 bytes) | idem |
| `GET http://127.0.0.1:8090/api/v1/mobile/version` | **200** (173 bytes) | idem |
| `GET http://127.0.0.1:8089/` e `:8088/` | **200** (4.554 bytes) | idem |
| Healthchecks | backend `healthy`, frontend `healthy` | `docker inspect` |

Observações honestas:
- Um `compose up` interrompido por reinício do servidor chegou a **remover** os
  containers de backend/frontend; ambos foram recriados/subidos em seguida.
- O frontend ficou com nome temporário
  `a4136e78fab8_gasflow-hs-lab-frontend` (artefato do `up` interrompido). É o
  mesmo serviço do projeto `gasflow-hs-lab`; pode ser normalizado num próximo
  `compose up` sem o overlay parcial.
- Causa dos exits anteriores confirmada no relatório de retomada: backend 255 =
  `redis.exceptions.TimeoutError` no rate limiter; frontend 137 = encerramento
  (SIGQUIT/SIGKILL), **não** OOM (`OOMKilled=false`).

### 2.2 Fluxo real de entrega contra o stack containerizado

Executado por HTTP contra `http://127.0.0.1:8090` (mesmo backend que o APK usa),
com usuário de laboratório `lab_entregador` (tenant `gasflow_home_server_lab`):

```
driver_login_http: 200   (tenant=gasflow_home_server_lab, role=DRIVER)
deliveries_http: 200     (2 entregas)
delivery_id: 1425fe7b-15d3-4755-b21b-b93f50a4f046
status_before: ASSIGNED
start_http: 200          {"success":true,"version":3}
arrive_http: 200         {"success":true,"version":4}
complete_http: 200       {"success":true,"version":5}
replay_http: 200         {"success":true,"idempotent_replay":true}
status_after: DELIVERED
```

Conferência no PostgreSQL (`gasflow_lab`):

| Verificação | Antes | Depois |
|---|---|---|
| `delivery_records.status/version` | `ASSIGNED / 2` | **`DELIVERED / 5`**, `proof_type=MANUAL_CONFIRMATION`, `delivered_at=2026-12-12 15:20:51Z` |
| `stock_movements` (total) | 7 | **8** (exatamente +1) |
| Movimento gerado | — | `SALE`, produto `000005`, `quantity=2`, `full_delta=-2`, `empty_delta=+2`, `reference=DELIVERY/1425fe7b` |
| `driver_stock` (000005) | `0` cheios / `1` vazio | `0` cheios / `3` vazios |
| Replay com a mesma `idempotency_key` | — | **não** criou segundo movimento (total seguiu 8) |

Logs do backend na janela: **nenhum** `ERROR`/`Traceback`/`500`; apenas o
`404` esperado de uma rota de admin tentada com prefixo errado durante o setup.

> Nota de laboratório: a senha do usuário `lab_entregador` no banco **de lab**
> foi redefinida por script administrativo (hash bcrypt gerado pela própria
> aplicação, `must_change_password=false`), porque a senha do seed não estava
> mais disponível em `lab-credentials.txt`. A senha não é registrada em lugar
> algum deste relatório e pode ser trocada novamente pelo fluxo normal de reset.

### 2.3 Correções de código (não commitadas)

1. **Timeline tratava `PENDING` como "Entrega atribuída"** — o pedido existia,
   mas não estava atribuído ao motorista. Agora `PENDING` não acende etapa
   alguma e mostra aviso ("Aguardando atribuição pela operação").
2. **Falso sucesso ao concluir** — `enqueueAction` aplicava o status otimista
   mesmo quando `flush()` devolvia `{sent:0, failed:1}`; o app ficava em
   `ARRIVED` local com o servidor em `EN_ROUTE` (próxima ação → 400). Agora só
   aplica o otimista se o item ficou `synced`; caso contrário mostra erro e
   recarrega do servidor (`refreshDelivery`).
3. Regras da timeline movidas para `mobile/src/logic/deliveryFlow.ts` (módulo
   puro) e cobertas por testes.

### 2.4 Testes

- `node --test tests/deliveryFlow.test.ts` → **9/9 pass** (inclui `PENDING`,
  cadeia ASSIGNED→EN_ROUTE→ARRIVED→DELIVERED e `FAILED`).
- `node --test "tests/**/*.test.ts"` (suíte completa do app) → **297/297 pass**,
  `fail 0`, ~25,6 s.

### 2.5 Estado do host ao final (15:59Z) — degradado

Após a 4ª tentativa de pull (interrompida), **todos** os containers do
`gasflow-hs-lab` passaram a aparecer como `Up (unhealthy)` — inclusive
`postgres`, `redis`, `caddy` e `whatsapp`, que não receberam nenhuma alteração.
Isso indica saturação do host/engine (healthchecks estourando por timeout), não
uma regressão introduzida no stack: o fluxo da seção 2.2 foi concluído com
sucesso antes desse ponto, e o overlay só altera publicação de portas. O estado
final fica registrado como **degradado**, pendente de uma janela estável do
host para reconfirmar `healthy` e repetir a verificação de `/health`.

## 3. Emulador Android em Docker — BLOQUEADO

| Item | Estado |
|---|---|
| `/dev/kvm` no Docker | presente (validado em 11/12; **não** revalidado nesta execução) |
| `budtmo/docker-android:emulator_12.0` | **pull cancelado 4×** por reinício do servidor; na última tentativa o Docker Desktop chegou a responder `500 Internal Server Error` na API do daemon. Nenhuma conclusão registrada |
| Container `gasflow-android-s10` | **não criado** (`docker ps -a` sem correspondência) |
| APK instalado no emulador | **não executado** |
| Fluxo no emulador | **não executado** |

O fluxo real foi validado contra o **backend containerizado** (seção 2.2), mas
**não** no emulador. Não há como aprovar "app rodando no emulador" sem essa
evidência.

## 4. Matriz honesta (somente o que tem evidência)

> "Aprovado" = verificação com saída registrada nesta execução. Sem percentuais.

| Área | Executados | Aprovados | Falhos | Bloqueados | Não executados |
|---|---:|---:|---:|---:|---:|
| Home Server (subir/health/ready/versão/frontend) | 7 | 7 | 0 | 0 | 0 |
| Fluxo de entrega (start/arrive/complete) | 3 | 3 | 0 | 0 | 0 |
| Idempotência (replay da conclusão) | 1 | 1 | 0 | 0 | 1 (concorrência) |
| Estoque (movimento único na conclusão) | 1 | 1 | 0 | 0 | 2 (estorno/cancelamento) |
| Correção timeline `PENDING` | 1 | 1 | 0 | 0 | 0 |
| Correção falso sucesso no `flush` | 1 | 1 | 0 | 0 | 0 |
| Testes unitários do app | 2 | 2 (9 + 297) | 0 | 0 | 0 |
| Testes backend (pytest) | 0 | 0 | 0 | 0 | 1 |
| Emulador Android (Docker) | 1 | 0 | 0 | **1** (pull/boot) | 3 (instalar, abrir, fluxo) |
| Celular físico S10 | 0 | 0 | 0 | 1 (desconectado) | 2 |
| Offline/sincronização no aparelho | 0 | 0 | 0 | 0 | 3 |
| Segurança/segredos | 1 | 1 (senha mascarada no relatório) | 0 | 0 | 3 |
| OTA/manifesto | 0 | 0 | 0 | 0 | 2 |

## 5. Arquivos alterados/criados nesta execução

**Código (não commitado):**
- `GasFlow/mobile/src/logic/deliveryFlow.ts` — `DELIVERY_STEPS`,
  `currentStepIndex`, `stepState`.
- `GasFlow/mobile/src/screens/DeliveryDetailScreen.tsx` — usa o módulo puro;
  aviso para `PENDING`.
- `GasFlow/mobile/src/containers/wired.tsx` — `refreshDelivery` + checagem de
  `client_action_id` antes do status otimista.
- `GasFlow/mobile/tests/deliveryFlow.test.ts` — testes novos.

**Infra/evidência:**
- `GasFlow-integration/docker-compose.homolog-exec.yml` (novo) — publica
  `8090` (backend) e `8088`/`8089` (frontend) sem tocar volumes/redes.
- `GasFlow/docs/reports/gasflow-host-android-2026-12-11/exec-20261212-1/` —
  logs, scripts e estado desta execução.
- `GasFlow/docs/reports/gasflow-host-android-2026-12-11/RESULTADO-2026-12-12.md`
  (este arquivo).

**Estado do banco de lab:** 1 entrega concluída de teste (`000002` →
`DELIVERED`) e 1 movimento de estoque `SALE` (−2/+2) no produto `000005`;
senha de `lab_entregador` redefinida. Tudo em `gasflow_lab` (laboratório).

## 6. Pendências reais (o que falta para "missão completa")

1. **Emulador**: concluir `docker pull`, criar `gasflow-android-s10`
   (KVM, S10, VNC só em localhost, 4 GB/2,5 CPU), instalar o APK 1.2.4 e repetir
   o fluxo na UI — com logcat e screenshot.
2. **S10 físico**: reconectar e repetir a conclusão com o build corrigido
   (a falha de 11/12 é explicada pelo falso sucesso do `flush`, agora corrigido).
3. **Offline real**: modo avião → ação → reconexão → sincronização única.
4. **pytest do backend** (`test_mobile_version.py`) e regressão completa.
5. **OTA**: decidir `apk_sha256`/`apk_size_bytes` nulos no manifesto.
6. **Mascarar** `app-login-2.png` antes de compartilhar qualquer pasta de
   evidências (contém a senha antiga do laboratório).
7. **Commit** (sem push) somente após 1–5, com revisão dos 8 arquivos + novos.

## 7. Reversão

| Mudança | Como reverter |
|---|---|
| Overlay de portas | subir backend/frontend sem `docker-compose.homolog-exec.yml`; apagar o arquivo se descartado |
| Nome temporário do frontend | `docker compose ... up -d frontend` sem interrupção |
| Senha do `lab_entregador` | reset pelo fluxo administrativo (ou re-seed do laboratório) |
| Entrega de teste concluída | dados de laboratório; re-seed recria o cenário |
| Código mobile | `git checkout --` nos 4 arquivos listados (nada commitado) |
| Windows/WSL | nenhuma alteração aplicada |
