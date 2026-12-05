# GasFlow — Mapa de Integração e Plano de Finalização

| | |
|---|---|
| **Data** | 2026-11-30 |
| **Fase** | Zero → plano (nenhuma implementação iniciada) |
| **Base** | `docs/finalizacao/00-INVENTARIO-ECOSSISTEMA.md` |
| **Árvore de referência** | `GasFlow-f8` · `main` / `feat/f8-home-server-ui` · `0c69834` |
| **Regra** | Nenhum merge dos branches antigos: históricos sem ancestralidade comum |

---

## 1. Arquitetura alvo (single-company, Marcos Gás)

```
                         ┌──────────────────────────────┐
   Internet ── HTTPS ───▶│  Tunnel (Cloudflare)         │
                         └──────────────┬───────────────┘
                                        │ TLS
                         ┌──────────────▼───────────────┐
                         │  Caddy (LAN + proxy)         │
                         └───┬──────────────┬───────────┘
                             │              │
                   ┌─────────▼───┐   ┌──────▼─────────┐
                   │ Frontend    │   │ Backend FastAPI│
                   │ comercial   │   │ (autoridade)   │
                   └─────────────┘   └──┬─────┬───┬───┘
                                        │     │   │
                              ┌─────────▼┐ ┌──▼─┐ ┌▼────────────┐
                              │PostgreSQL│ │Redis│ │WhatsApp gw  │
                              └──────────┘ └────┘ └─────────────┘
                                        ▲
        ┌───────────────┬───────────────┼────────────────┐
        │               │               │                │
  ┌─────▼─────┐  ┌──────▼──────┐  ┌─────▼──────┐  ┌──────▼───────┐
  │ Driver App│  │ GasFlow     │  │ Agente de  │  │ Observab.    │
  │ (RN)      │  │ Server      │  │ integração │  │ Prom/Graf/AM │
  └───────────┘  └─────────────┘  └────────────┘  └──────────────┘
```

**Autoridades:**
- Regras de negócio e permissões: **backend** (nunca o frontend).
- Dados oficiais: **PostgreSQL** no Home Server.
- Arquivos/comprovantes: armazenamento do servidor.
- Celular: cache + fila offline, nunca fonte independente.
- GasFlow Server: **somente administração/monitoramento** do Home Server; não é o frontend comercial.

---

## 2. Matriz de integração

| Componente | Integra com | Estado atual | Ação necessária | Decisão |
|---|---|---|---|---|
| Frontend comercial | Backend REST/WS | Integrado; último verde em `/srv` | Reexecutar gate em `main`; validar E2E | **MANTER** |
| Driver App (RN) | Backend (login, QR, entregas, tracking) | Integrado; APK não revalidado | Recompilar/instalar; validar offline e comprovante | **MANTER** |
| GasFlow Server | Backend `/api/admin/server/overview` | Validado em F3.4.4 **contra `/srv`** | Versionar endpoint e reconciliar árvores | **MANTER, com correção** |
| WhatsApp gateway | Backend/PostgreSQL | Gateway healthy; sessão desconectada; dry-run | Vincular número e homologar envio | **MANTER** |
| Agente de integração | Backend | Integrado (pull/IPC) | Validar em homologação | **MANTER (secundário)** |
| Desktop all-in-one | Embute frontend+backend+agente+WhatsApp | Release 1.2.1 antiga; sem assinatura | Não usar como base da nova implantação | **LEGADO** |
| Relay de rastreio | Mobile → desktop → backend | Legado; fora do caminho atual | Não integrar ao novo deployment | **NÃO USAR** |
| Páginas web de entregador | Backend | Duplicam o app nativo | Congelar; não evoluir | **LEGADO** |
| Caddy | Frontend/backend/WhatsApp | Rodando, healthy, TLS LAN | Validar rotas e certificados | **MANTER** |
| Cloudflare Tunnel | Caddy | Container Up, registro inválido | Recriar túnel/token e testar externamente | **CORRIGIR (BLOQUEADO)** |
| Backup systemd | PostgreSQL + `/mnt/c` | Diário OK; sem mídia externa | Adicionar SSD e cópia da chave | **CORRIGIR (BLOQUEADO)** |
| Observabilidade | Containers/VM | Prometheus/Grafana/AM/exporters healthy | Validar alertas e dashboards | **MANTER** |
| Worktrees/branches antigos | — | Históricos sem ancestralidade | Arquivar como evidência; não mergear | **NÃO INTEGRAR** |
| `/srv/gasflow-native` | Produção | Commit não presente no repo | Reconciliar com `main` e versionar | **CORRIGIR (P0)** |

---

## 3. O que já está integrado de fato

1. **Frontend ↔ Backend**: login JWT/refresh, RBAC, pedidos, clientes, produtos, entregas,
   financeiro, WhatsApp, relatórios, tracking.
2. **Mobile ↔ Backend**: login, pareamento por QR (desafio de uso único), rota, `start/arrive/complete`,
   tracking e fila offline persistida.
3. **WhatsApp ↔ Backend/DB**: contatos/CRM, campanhas, automações, credencial de serviço.
4. **GasFlow Server ↔ Backend**: login administrativo real, overview autenticado, logout e
   `safeStorage` (comprovado na F3.4.4 contra a árvore de produção).
5. **Infra**: Caddy, PostgreSQL, Redis, Prometheus, Grafana, Alertmanager, exporters e backup diário.
6. **CI**: workflows de backend, frontend, WhatsApp, mobile, agente, desktop, migrações, Trivy,
   E2E, build/push e release.

## 4. O que está integrado apenas parcialmente

| Item | Falta |
|---|---|
| QR de pareamento | Tela administrativa no frontend para gerar/revogar o desafio |
| Comprovante de entrega | Foto/assinatura/OTP no app (hoje só confirmação manual) |
| Offline | Validação em aparelho real com perda/retorno de rede |
| WhatsApp | Sessão real e envio fora do `dry-run` |
| Tunnel | Registro válido e teste por rede externa |
| Backup | Mídia fisicamente independente e cópia externa da chave |
| GasFlow Server | Assinatura de código e versionamento do `server_overview` |
| Reproducibilidade | Build de imagem a partir de `main` com digest comprovado |

## 5. O que não deve ser integrado

- **Branches/worktrees antigos** como base de código: históricos sem merge-base com `main`.
- **Relay próprio**: substituído por Caddy + cloudflared no desenho atual.
- **Desktop all-in-one** como produto principal: mantido apenas como legado/fallback.
- **Páginas web de entregador** como substitutas do app nativo.
- **Segunda fonte de dados** (SQLite paralelo, cache local como verdade, banco de mocks).
- **Mocks** como prova de homologação.

## 6. Dependências e ordem de execução

```
P0-1 Reconciliar /srv ↔ main e versionar server_overview
      │
      ├─▶ P0-2 Gate de testes completo na árvore reconciliada
      │        │
      │        ├─▶ P1-1 Corrigir Tunnel e validar acesso externo
      │        ├─▶ P1-2 Backup em mídia externa + teste de restauração
      │        └─▶ P1-3 WhatsApp: sessão real + envio controlado
      │
      └─▶ P1-4 QR de pareamento no frontend (UI)
               │
               └─▶ P1-5 Comprovante de entrega no app (foto/OTP)
                        │
                        └─▶ P2 E2E ponta a ponta (cenários A–H)
                                 │
                                 └─▶ P2 Release: assinatura, artefatos, rollback, manuais
```

**Regra:** não avançar para E2E/release enquanto P0-1/P0-2 não estiverem verdes.

## 7. Plano de finalização priorizado

### Etapa A — Reconciliar árvores (P0)

1. Comparar `/srv/gasflow-native` com `main` arquivo a arquivo, começando por:
   `backend/app/presentation/api/core/server_overview.py`, `backend/app/main.py`,
   `docker-compose.homeserver*.yml`, `deploy/home-server/*`, `frontend/nginx.conf`,
   `backend/tests/conftest.py`.
2. Trazer para `main` (ou para um branch de release) o que produção usa e não está versionado.
3. Garantir um único compose efetivo e um único projeto (`gasflow-m2-lab` vs `gasflow-hs-lab`).
4. Registrar HEAD, hashes e diff no relatório da fase.

**Critério de aceite:** `git status` de produção explicável; build da imagem a partir da árvore
versionada; `/api/admin/server/overview` presente e testado em `main`.

### Etapa B — Gate de qualidade na árvore reconciliada (P0)

1. Backend: suíte completa (`-m "not slow"` + slow), migrações com head único.
2. Frontend: testes + build.
3. WhatsApp: testes.
4. Mobile: instalar dependências, testes, typecheck; build Android.
5. GasFlow Server: typecheck + 46 testes + build + instalador.
6. E2E Playwright em stack isolada.

**Critério de aceite:** 0 falhas; nenhuma asserção enfraquecida; logs preservados como evidência.

### Etapa C — Infraestrutura (P1)

1. Tunnel: recriar/rotacionar token, subir cloudflared, comprovar URL externa e `/health` por rede
   diferente, com TLS validado.
2. Backup: conectar SSD (`/mnt/z`), replicar dump cifrado, copiar chave para fora da máquina,
   executar restauração isolada e medir tempo.
3. WhatsApp: vincular conta da empresa via QR e habilitar envio conforme decisão do proprietário.
4. Observabilidade: validar alertas de tunnel/backup/saúde.

### Etapa D — Funcionalidades faltantes (P1)

1. UI de pareamento QR no perfil do entregador (frontend).
2. Comprovante de entrega no app (foto e/ou OTP), persistido no servidor.
3. Refresh do Dashboard do GasFlow Server após login/logout (correção já validada e revertida na F3.4.4).

### Etapa E — Homologação (P2)

Cenários A–H do prompt mestre, com dados de teste identificados, incluindo offline e recuperação.
Homologar ADMIN, MANAGER, OPERATOR e DRIVER.

### Etapa F — Release (P2)

Artefatos, hashes, assinatura (pendência separada), rollback, manuais e relatório final.

## 8. Critérios de aprovação por etapa

| Etapa | Aprovação |
|---|---|
| A | Produção reproduzível a partir do Git; endpoint de overview versionado |
| B | Backend/frontend/WhatsApp/mobile/server-app verdes; E2E verde |
| C | Tunnel acessível externamente; restore comprovado; WhatsApp pareado |
| D | QR gerado na UI; comprovante persistido; refresh correto |
| E | Ciclo pedido→entrega→pagamento→caixa comprovado |
| F | Artefatos com SHA256, instalação limpa e rollback testado |

## 9. Riscos do plano

- Reconciliar árvores pode revelar correções feitas só em produção e nunca testadas em `main`.
- O tunnel pode exigir ação no painel Cloudflare (conta/domínio) — condição externa.
- A mídia de backup depende de hardware do proprietário — condição externa.
- A assinatura de código não será contratada nesta fase; instalação seguirá sujeita ao Smart App Control.

## 10. Fora de escopo (confirmado)

SaaS multi-tenant, planos/assinaturas, cobrança recorrente, Play Store, novos frameworks,
refatorações extensas, troca de tecnologia por preferência e funcionalidades cosméticas antes
da estabilização dos fluxos.
