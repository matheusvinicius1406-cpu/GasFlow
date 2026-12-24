# GasFlow — Onda 1: Diagnóstico Técnico (somente leitura)

Data: 2026-12-24
Branch: `main` · HEAD `8e3109025e1ceccc80348bbc8ada32ee0254431b` (`origin/main` idêntico)
Escopo: auditoria do ecossistema GasFlow sem alteração de código, dados ou configuração.
Ambiente observado: Windows 11 (workdir `C:\Dev\GasFlow`), Docker Desktop com stack `gasflow-home-server` (6 containers healthy), Zrok ativo, tarefas agendadas do Home Server.

> Nada foi editado em código, banco, containers, firewall, DNS, proxy ou rede durante esta onda.

---

## 1. Sumário executivo

O repositório já tem uma base funcional extensa e o Home Server está operacional: os 6 containers sobem healthy, `/health` e `/ready` respondem, o backend fala com PostgreSQL/Redis/WhatsApp, o Zrok público responde 200 e a IA responde de verdade via OpenRouter em modelo `:free` verificado. As maiores divergências em relação ao que foi pedido são de **consolidação e alinhamento de produto**, não de ausência total de implementação.

Principais achados:

1. **Desktop abre direto no backend web** (`loadURL(backendUrl())`), sem splash próprio, sem tela de health do backend e sem login nativo. O login acontece na SPA (`/app/login`) carregada dentro da janela. Existe single-instance lock e bloqueio de navegação externa.
2. **WhatsApp ainda tem resíduo de tecnologia paralela**: dependência `whatsapp-web.js`/`puppeteer` e motor `wwebjs` no `provider-manager`, além do painel `wa-web-panel` (WebContentsView em `web.whatsapp.com`) embutido em Contas & Conexão. O Baileys é o motor default e o que roda em produção. O `settings.json` local está com `waWebPanel.enabled = true`. A UI de conversas cobre lista/detalhe/takeover/reply texto, mas não todo o suporte real do Baileys (mídia, status, contatos, presença, etc.).
3. **IA não está indisponível em produção hoje**: teste real no container retornou `error=None`, `content=OK`, `provider=openrouter`. O modo `multi` está com custo zero fail-closed, somente OpenRouter habilitado/verificado (Groq, Z.AI, Gemini, SambaNova, Cohere desabilitados no `.env`). Há resíduos legados no Desktop (`ollamaBaseUrl`, `ollamaTextModel`, estado antigo `ai` em `settings.json`) e a mensagem genérica “IA temporariamente indisponível” ainda é usada em caminhos de erro de rede/quota.
4. **Mapas usam Leaflet + OSM**, porém `OSRM_BASE_URL` está vazio e não há provedor real de rotas configurado (o domínio prevê fallback). O depósito ainda **não tem coordenadas oficiais** configuradas (nem `.env` nem UI); a própria tela comercial informa “As coordenadas oficiais do depósito ainda não foram fornecidas”. Há múltiplas superfícies de mapa (Central de Despacho, Entregas, Rastreio público, RouteReplay, Mapa de Calor) compartilhando `DriverMap`.
5. **Site público já existe e está separado** (`/`, `/produtos`, `/pedir`, `/acompanhar`, `/atendimento`, `/track/:token`), com APIs públicas no backend. Porém **não existe o módulo interno “Site e Vendas Online” nem a tela “Configurações → Integrações → Site GasFlow”**; a navegação atual só tem “Configurações comerciais” e “Integrações” (que trata de sites de revenda). O catálogo público está vazio por ausência de dados comerciais reais no tenant `default` (não inventar).
6. **GasFlow Server**: TLS estrito já está habilitado (`rejectUnauthorized: true`; sem `rejectUnauthorized:false`), IPC com allowlist, login admin com token em `safeStorage`, contexto isolado, navegação restrita, permissões negadas, `server_overview` com fonte/escopo/horário. O erro de conexão provável é o default `baseUrl: "https://127.0.0.1"` com CA interna do Caddy não confiada pelo Windows (`curl -k` responde 200; validação estrita falha). Não existe terminal irrestrito; também não há ainda trilha de auditoria explícita das ações do app server nem confirmação/locks para operações mutáveis (que hoje não são expostas).
7. **Home Server/Zrok**: reserva e URL `https://gasflow-server.shares.zrok.io` preservadas e respondendo 200; processo zrok rodando; watchdog agendado; várias tarefas antigas desabilitadas convivem com as oficiais. O log histórico do backend registra falhas de gate Alembic em restarts passados, mas o estado atual está healthy.
8. **Community Scripts** é focado em Proxmox VE/Incus (containers/VMs Linux), não em Windows nativo. Nada deve ser instalado agora; ferramentas candidatas (Docker, backups, VPN etc.) só após inspeção do código-fonte e autorização explícita, sem `curl | bash` e sem alterar firewall/DNS/proxy/rede.

---

## 2. Matriz de componentes

| Componente | Implementação atual | Problema identificado | Dependências | Correção necessária | Risco |
|---|---|---|---|---|---|
| Desktop (Electron) — shell | `desktop/src/main/index.ts`: `createWindow()` → `mainWindow.loadURL(backendUrl())`; single-instance lock; `will-navigate` restrito à origem; links externos no navegador do SO; permissões de dispositivo negadas | Não há splash próprio, checagem de health do backend antes da UI nem fluxo nativo login → app → logout. Depende 100% da SPA web carregada | Backend local (`backend/desktop_entry.py`, PyInstaller) ou Home Server em modo central; preload/IPC | Adicionar splash própria, orquestração health → login → ambiente autenticado, logout de volta ao login, proteção de deep links/rotas, evitar múltiplas instâncias (já há lock) | Médio (muda bootstrap/janela; testar empacotamento e modo central) |
| Desktop — settings/config | `%APPDATA%\gasflow-desktop\settings.json` com `mode=local`, `gasflowApiUrl=http://localhost:8000`, `gasflowToken` vazio, `waEnabled=true`, `waPort=3101`, `waWebPanel.enabled=true`; segredos via `safeStorage` | Resíduos legados de Ollama (`ollamaBaseUrl`, `ollamaTextModel`, `ollamaVisionModel`, `ai` de 2026-11-14) e flag `waWebPanel` ligada localmente, contrária à decisão de eliminar WhatsApp Web/WebView | `desktop/src/main/config.ts` | Limpar/normalizar chaves obsoletas com migração segura; remover `waWebPanel`; garantir que nenhum fluxo use Ollama/IA local | Baixo/médio (migração de settings do usuário) |
| WhatsApp — serviço | `whatsapp/src/provider/baileys-engine.ts` real; `provider-manager.ts` escolhe `WA_ENGINE` default `baileys`; contas `primary`/`secondary`; rotas de contas/mensagens/mídia/contatos/campanhas/listas | Ainda declara e importa `whatsapp-web.js` (`Client`, `LocalAuth`, `MessageMedia`) e `puppeteer` em `package.json`, com fallback `wwebjs` e sessões `wwebjs_auth/`; log de produção: `service-credentials.missing` para conta `secondary` | Baileys `@whiskeysockets/baileys`, backend, credenciais de serviço por conta | Remover `whatsapp-web.js`/`puppeteer` e caminho `wwebjs` (com plano de migração/limpeza de sessão antiga), manter só Baileys; corrigir credencial da conta secundária; completar cobertura real do Baileys | Médio (risco de regressão de conexão; precisa plano de rollback por backup de sessão) |
| WhatsApp — painel Desktop/Web | `wa-web-panel.ts` (WebContentsView em `web.whatsapp.com`, device #2 só pairing/status); `WhatsAppWebPanelPage` embutido em Contas & Conexão e na home do módulo | Tecnologia paralela de conexão WhatsApp Web/WebView, exatamente o que deve ser eliminada; flag default off, mas ligada no settings local; UI pode sugerir duas sessões/dispositivos | Electron WebContentsView, `settings.waWebPanel`, `frontend/features/whatsapp/WhatsAppWebPanelPage.tsx` | Remover painel WebView, flag e IPC associados; central “Contas & Conexão” única com WhatsApp 1 e WhatsApp 2 baseada em Baileys (QR/pairing, status, logout, reconexão) | Médio (remover UI/flags e código; validar testes e empacotamento) |
| WhatsApp — UI de conversas | `ConversationsPage.tsx`: lista/detalhe, polling 5–10s, takeover/release, resposta texto; `WhatsAppPage.tsx` gerencia contas/QR | Não cobre interface completa de conversas/status/contatos/mídia conforme suporte real do Baileys (renderizar/enviar mídia, status de entrega/leitura, presença, contatos, etc.); números de contas e estados precisam unificar em “Contas & Conexão” com WhatsApp 1 e WhatsApp 2 | API backend `/whatsapp/*` (gateway, accounts) e serviço WhatsApp | Evoluir UI para conversas completas e status por conta; integrar mídia/contatos/eventos reais do Baileys; sem simular recursos | Médio (muitas telas e contratos de API) |
| IA — backend | `AI_PROVIDER=multi`, `AI_ZERO_COST_ONLY=true`, `AI_ALLOW_PAID_MODELS=false`; prioridade `openrouter,groq,zai,gemini,sambanova,cohere`; só OpenRouter `enabled/verified` com `nvidia/nemotron-3.5-lightning:free` e `nvidia/nemotron-3.5-super-vl:free`; `MultiProviderOrchestrator` com Cost Guard | Hoje funcional (teste real OK). Riscos: provedor único habilitado (sem fallback se OpenRouter cair/limite estourar); mensagem genérica “IA temporariamente indisponível” para `LLM_UNAVAILABLE/LLM_HTTP_ERROR`; `ai/status` usa `health_check` e não chamada real | OpenRouter API (chave no `.env`), limites 40/dia global, 10/dia usuário, 5 RPM, 2 concorrentes, circuit breaker | Verificar/categorizar erros de quota/indisponibilidade sem expor detalhes; manter fail-closed; opcionalmente habilitar outro provedor gratuito verificado se autorizado; alinhar UI/status e limpar config morta | Baixo (não alterar política de custo zero) |
| IA — Desktop/UI | Desktop não instancia mais IA local; logs “Ollama removido / auto-provisionamento desativado”; `AISettings.tsx` no frontend | `settings.json` local ainda guarda campos Ollama e estado antigo `ai.state=ready` com `qwen3:0.6b`; pode confundir diagnóstico/UI legada | `desktop/src/main/index.ts`, `config.ts`, `AISettings.tsx` | Remover referências legadas restantes e garantir que a UI reflita apenas IA online/backend; nunca fallback local | Baixo |
| Mapas — componentes | `DriverMap.tsx` (Leaflet + tiles OSM) usado em `DispatchBoardTab` (Central de Despacho), `DeliveriesPage`, `PublicTracking`, `RouteReplay`; `DeliveryHeatmap`/`MapaCalorSection` no Financeiro | Múltiplas telas com mapa e recursos sobrepostos; consolidação desejada em “Central de Despacho — GasFlow” ainda não feita; sem coordenadas reais do depósito; sem provedor real de rotas | Leaflet/OSM, APIs de dispatch/entregas/tracking/routing, settings comerciais | Consolidar mapas redundantes na Central de Despacho sem perder recursos; configurar depósito com localização real validada (não usar localização do PC); validar rota real via OSRM/Valhalla/GraphHopper quando houver dados | Médio/alto (refatoração de telas + geodados) |
| Mapas — backend/rotas | `routing.py` abstrai `RoutingProvider`/`GeocodingProvider`; existem `MockRoutingProvider`/`MockGeocodingProvider`; `settings.osrm_base_url` está vazio no container; `docs/routing/osrm.md` descreve OSRM opt-in | Sem OSRM/Valhalla/GraphHopper ativo, rotas/distâncias não são reais; não há dados cartográficos de Icoaraci/Belém-PA verificados/importados neste diagnóstico | `OSRM_BASE_URL`, serviço OSRM (não é serviço do compose atual), Overpass/Nominatim/IBGE | Subir/configurar roteador real com dados OSM verificáveis (ou usar fonte pública com consentimento/limites), nunca inventar ruas; geocodificar endereços de Icoaraci/Belém-PA com fonte e validação | Médio/alto (depende de serviço externo/self-hosted e dados) |
| Site público e vendas online | Rotas públicas em `frontend/src/features/public/*` (`PublicHomePage`, `PublicCatalogPage`, `PublicOrderPage`, `PublicTrackPage`, `PublicContactPage`, `PublicLayout`, `publicApi`); APIs `public_catalog` (`/config`, `/version`, `/products`), `public_orders`, `public_contact`, `public_tracking`, `public_signup`; catálogo usa backend como fonte | Não existe módulo interno “Site e Vendas Online” na navegação; “Configurações comerciais” concentra controle do site/preços; `IntegrationsPage` é para sites de revenda, não para “Site GasFlow” (conectividade/API/monitoramento). Catálogo público está `[]` porque não há dados comerciais reais no tenant `default` | Backend público, settings comerciais, tenant default, SPA pública | Criar módulo “Site e Vendas Online” (operação comercial) e “Configurações → Integrações → Site GasFlow” (status/API/monitoramento); manter backend como fonte única de catálogo/estoque; cadastrar dados reais somente quando fornecidos | Médio (novas telas + RBAC + contratos) |
| GasFlow Server — TLS/endereço | `server-app/src/main/security.ts`: `rejectUnauthorized: true`; `probe.ts` usa `STRICT_TLS_OPTIONS`; `config-file.ts` default `baseUrl: "https://127.0.0.1"`; config local atual igual | Erro provável “CA interna não confiável”: Caddy usa `local_certs` + `tls internal`; com validação estrita, `https://127.0.0.1` falha se a CA raiz do Caddy não estiver no trust store do Windows. `curl -k` retorna 200, `http://127.0.0.1` retorna 200; `https://192.168.0.147` retornou 000 no host (verificar binding/firewall) | Caddy CA interna, trust store Windows/Electron, `server-config.json` | Corrigir endereço/TLS sem `rejectUnauthorized:false`: confiar na CA interna (instalação documentada/`NODE_EXTRA_CA_CERTS`/trust store) e/ou usar hostname/SAN válido; validar `https://127.0.0.1` e `https://192.168.0.147`/`gasflow.home`; preservar reserva Zrok e URL pública | Médio (mexe em confiança de certificado; não desabilitar segurança) |
| GasFlow Server — camada admin | `server-app/src/main/ipc.ts`: allowlist fixa de canais (`server:*`, auth); `probe.ts`: probes com timeout 6s/12s, `loginAdmin` via `/api/auth/login`, token em `safeStorage`/env; `index.ts`: `contextIsolation`, `nodeIntegration:false`, `webSecurity:true`, `will-navigate` restrito, permissões negadas; backend `server_overview.py` somente leitura com fontes/escopo/horário/validade e `unknown` quando não há dado | Não há terminal irrestrito (bom). Faltam evidências de auditoria dedicada das ações administrativas do app server e de RBAC/confirmação/locks para operações (hoje só leitura/diagnóstico). Indicadores precisam ser exibidos com fonte/horário/validade na UI | Backend `/admin/server/overview`, role admin, Prometheus (escopo WSL2), backup status | Manter allowlist/read-only; se adicionar ações mutáveis, exigir confirmação, lock, timeout, auditoria e RBAC; validar visualização de fonte/horário/validade | Médio (expansão de superfície admin) |
| Home Server — stack | `docker compose ls`: `gasflow-home-server` running(6): frontend, backend, caddy, whatsapp, postgres, redis todos healthy; `/health` ok; `/ready` ok (db/redis/whatsapp) | Nenhum problema ativo detectado. Logs antigos do backend mostram `RuntimeError: schema PostgreSQL fora do Alembic head` em restarts passados; validar que não há migration pendente agora. Tarefas antigas desabilitadas coexistem com oficiais | Docker Desktop, compose prod/homeserver/home-server, `.env`, Caddy | Manter gate Alembic no deploy; verificar backup/restore e limpar tarefas duplicadas/legadas somente com autorização | Baixo no estado atual; médio em deploy |
| Home Server — Zrok | Processo `zrok` ativo (PID 10704); `GasFlow Official Zrok Share` Running; `GasFlow Official Zrok Watchdog` Ready; `https://gasflow-server.shares.zrok.io` responde 200; compose/env com `GASFLOW_LAN_IP=192.168.0.147`, `GASFLOW_EDGE_CIDR=172.30.0.0/24` | Preservar reserva `public:gasflow-server` e URL; não criar nova reserva; evitar duplicidade de supervisores/watchdogs | Zrok CLI/serviço, tarefas agendadas, Caddy | Manter watchdog/supervisor atuais; documentar recuperação; não alterar rede/proxy sem autorização | Baixo |
| Home Server — backups | Scripts em `deploy/home-server/` (`backup-*`, `verify-backup-integrity.sh`, `restore-verify-*`, tarefas PowerShell); tarefas ativas: `GasFlow Official Backup`, `GasFlow Backup Internal`, watchdog; `GasFlow Backup SSD`/outras desabilitadas | Não foi verificado nesta onda o último artefato de backup nem execução de restore drill atual; `server_overview` retorna `unknown` quando `BACKUP_DIR/status.json` ausente (comportamento correto) | `BACKUP_DIR`, tarefas agendadas, pg_dump/pg_restore | Validar último backup, hash e restore em banco descartável antes de qualquer deploy; documentar status no relatório final | Médio (recuperação) |
| Community Scripts | Site oficial pesquisado (`https://community-scripts.org/`): 885 scripts para Proxmox VE e Incus (containers/VMs Linux) | Não é catálogo para Windows nativo; instalar scripts remotos sem inspeção viola regra do projeto; não há Proxmox/Incus identificado neste host | Proxmox VE/Incus (se adotado), GitHub community-scripts | Não instalar nada agora. Se houver host Proxmox/Incus, inspecionar script no GitHub e obter autorização antes; candidatos a avaliar: Docker, Portainer/Arcane, Kopia/PG Back Web (backup), Tailscale/NetBird (acesso remoto), Uptime Kuma/Scrutiny (monitoramento) — sem alterar firewall/DNS/proxy/rede | Baixo (decisão apenas) |

---

## 3. Evidências detalhadas

### 3.1 Repositório e ambiente

- `git status --short` vazio; `HEAD` e `origin/main` em `8e31090` (`fix(deploy-gate): read pg_restore --list from stdin without "-"`).
- Containers: `gasflow-frontend`, `gasflow-backend`, `gasflow-caddy`, `gasflow-whatsapp`, `gasflow-postgres`, `gasflow-redis` todos healthy.
- Backend `/health`: `{"status":"healthy","service":"gasflow-backend",...}`; `/ready`: `database=ok, redis=ok, whatsapp=ok`.
- `http://127.0.0.1/health` → 200; `https://127.0.0.1/health` (sem validação de CA) → 200; `https://gasflow-server.shares.zrok.io/` → 200.
- Caddy: `local_certs` global, `tls internal`; certificados emitidos para `127.0.0.1`, `192.168.0.147`, `192.168.0.218`, `gasflow.home` (diretórios de `certificates/local`).
- Tarefas agendadas: `GasFlow Official`, `Official Backup`, `Official LAN Refresh`, `Official Network Failover`, `Official SSD Sync`, `Official Zrok Share` (Running), `Official Zrok Watchdog` (Ready); várias legadas `Disabled` (ex.: `GasFlow Home Server`, `Home Server Health`, `LAN IP`, `Backup SSD`, `Boot Evidence`).

### 3.2 Desktop

- `desktop/src/main/index.ts`:
  - `app.requestSingleInstanceLock()` com foco na instância existente.
  - `mainWindow.webContents.setWindowOpenHandler` → só `https://` no navegador do sistema, nega janela Electron.
  - `will-navigate` bloqueia URLs fora da origem do backend.
  - `setPermissionRequestHandler(... callback(false))`.
  - `mainWindow.once("ready-to-show", ...)` e `void mainWindow.loadURL(backendUrl())` (linha ~681).
  - Modo central inválido é fail-closed com diálogo e quit.
  - `plan.waWebPanel` instancia `ensureWaWebPanel()` quando `settings.waWebPanel.enabled === true`.
- `%APPDATA%\gasflow-desktop\settings.json` (inspeção sem expor segredos): `mode=local`, `gasflowApiUrl=http://localhost:8000`, `gasflowToken` vazio, `waEnabled=true`, `waPort=3101`, `waWebPanel={"enabled":true}`, `ollamaBaseUrl/ollamaTextModel/ollamaVisionModel` presentes, `ai={"state":"ready",...,"modelName":"qwen3:0.6b","lastCheck":"2026-11-14..."}`.

### 3.3 WhatsApp

- `whatsapp/package.json`: `"whatsapp-web.js": "^1.26.0"`, `"puppeteer": {"skipDownload": true}`, além de `@whiskeysockets/baileys` e `qrcode`.
- `whatsapp/src/provider/provider-manager.ts`: importa `whatsapp-web.js`; `EngineName = 'wwebjs' | 'baileys'`; default `baileys`; rollback por `WA_ENGINE=wwebjs`; `LocalAuth({ dataPath: wwebjs_auth/... })`; ramo Baileys real em `createAndInitializeBaileys()`.
- Logs do container `gasflow-whatsapp`: `incoming.bridge.wired accounts: primary, secondary`; `service-credentials.missing accounts: ["secondary"]`; `service-credentials.loaded accounts: ["primary"]`; `api.started port 3000`.
- Rotas do serviço: contas (`start`, `stop`, `logout`, `qr`, `health`, `messages`, `media`), status/qr/health, contatos (`sync`, `dedupe`), listas, campanhas, etc.
- Desktop `wa-web-panel.ts`: WebContentsView em `https://web.whatsapp.com`, device #2 para pairing/status, `partition: persist:wa-web-<accountId>`, flag `waWebPanel.enabled` default false, UA Chrome pinado; `WhatsAppWebPanelPage` aparece embutido em `WhatsAppPage.tsx` (Contas & Conexão e home do módulo).
- `ConversationsPage.tsx`: consome `/whatsapp/conversations`, detalhe, takeover/release/reply texto; polling de lista 10s e detalhe 5s. Sem renderização/envio de mídia ou eventos completos do Baileys na tela.
- Backend `presentation/api/whatsapp/gateway.py`: rotas de conversas (`GET /whatsapp/conversations`, `GET /{id}`, `POST /{id}/takeover`, `/release`, `/reply`).

### 3.4 IA

- `.env`: `AI_PROVIDER=multi`, `AI_ENABLED=true`, `AI_ZERO_COST_ONLY=true`, `AI_ALLOW_PAID_MODELS=false`, `AI_PROVIDER_PRIORITY=openrouter,groq,zai,gemini,sambanova,cohere`; `OPENROUTER_PRIMARY_MODEL=nvidia/nemotron-3.5-lightning:free`, `OPENROUTER_ADVANCED_MODEL=nvidia/nemotron-3.5-super-vl:free`; `GEMINI_ENABLED=false`, `GROQ_ENABLED=false`, `ZAI_ENABLED=false`, `SAMBANOVA_ENABLED=false`, `COHERE_ENABLED=false`; chaves OpenRouter presentes (não exibidas).
- Limites no container: `AI_GLOBAL_DAILY_LIMIT=40`, `AI_USER_DAILY_LIMIT=10`, `AI_GLOBAL_RPM_LIMIT=5`, `AI_MAX_CONCURRENT_REQUESTS=2`, `AI_TIMEOUT_SECONDS=60`, `AI_CIRCUIT_FAILURE_THRESHOLD=3`, `AI_CIRCUIT_COOLDOWN_SECONDS=120`.
- Teste real dentro do container:
  - `build_multi_provider()` → `MultiProviderOrchestrator`, `health True`.
  - `generate("Responda apenas: OK", max_tokens=32)` → `error=None`, `content_len=2`, `content=OK`, `provider=openrouter`, `attempts=[{'provider':'openrouter','outcome':'success'}]`.
- OpenRouter `/api/v1/models`: ambos os modelos `:free` encontrados com `pricing.prompt=0`, `pricing.completion=0`.
- `provider_status`: OpenRouter `enabled=true`, `billing_verified=true`, `eligible=true`, `models=[...:free]`; demais `enabled=false`, `block_reason=PROVIDER_DISABLED`.
- `backend/app/presentation/api/ai.py`: `GET /ai/status` decide `ready` por `provider.health_check()`; `/ai/test` converte `LLM_UNAVAILABLE`/`LLM_HTTP_ERROR` em “IA temporariamente indisponível.”.

### 3.5 Mapas e logística

- `frontend/src/components/map/DriverMap.tsx`: Leaflet + tiles OSM; marcadores de motoristas, paradas, polyline de trajeto, estado stale; usado em:
  - `features/dispatch/DispatchBoardTab.tsx` (Central de Despacho; mapa + filtros + seguir motorista + foco em próxima parada);
  - `features/deliveries/DeliveriesPage.tsx`;
  - `features/tracking/PublicTracking.tsx` e `RouteReplay.tsx`;
  - `features/finance/sections/MapaCalorSection.tsx` + `DeliveryHeatmap`.
- `backend/app/core/config.py`: `osrm_base_url = ""` (vazio no container), `osrm_timeout_seconds=2`, circuit breaker; `domain/delivery/routing.py` define `RoutingProvider`/`GeocodingProvider` e implementações mock; `docs/routing/osrm.md`.
- `backend/app/presentation/api/core/commercial_settings.py`: depósito lido de env (`resolve_depot_coordinates`) ou `commerce.depot_latitude/longitude` no settings; retorna `depot`/`depot_configured`. `.env` sem variáveis de depósito; `CommercialSettingsPage.tsx` mostra “As coordenadas oficiais do depósito ainda não foram fornecidas. Informe somente quando...”.
- `nav.tsx`: “Central de Despacho” (`/app/dispatch`), “Entregas” (`/app/deliveries`), “Motoristas” (`/app/drivers`). Rota `DispatchPage` em `/app/dispatch`.

### 3.6 Site público e vendas online

- Rotas públicas em `App.tsx`: `/` (PublicHomePage), `/produtos` (PublicCatalogPage), `/pedir` (PublicOrderPage), `/acompanhar` (PublicTrackPage), `/atendimento` (PublicContactPage), `/track/:token` (PublicTracking). Área interna protegida em `/app` com `ProtectedRoute`/`PermissionRoute`; login em `/app/login`.
- Backend: `public_catalog.py` (`GET /config`, `/version`, `/products`), `public_orders.py` (`POST ""`, `/track`, `/track-by-token`), `public_contact.py` (`GET /info`, `POST ""`), `public_signup.py` (`GET /invite/{token}`, `POST /signup`), `public_tracking.py` (`/link`, `/revoke/{driver_id}`, `GET /{token}`).
- Changelog 1.2.2: `/api/public/catalog/config` passou de 404 para 200; catálogo `[]` por ausência de dados comerciais reais no tenant `default`.
- `nav.tsx`: não há item “Site e Vendas Online”; seções internas são Dashboard, WhatsApp, Pedidos & Entregas, Clientes, Produtos & Estoque, Financeiro, Configurações (Geral, Configurações comerciais, Integrações, Usuários, Auditoria, Backup, Automações, IA).
- `IntegrationsPage.tsx`: “Sites de revenda conectados ao GasFlow” (integração de revendas, não “Site GasFlow”).
- `CommercialSettingsPage.tsx`: controla site/preços/agendamento/bairros/loja aberta/checklist incluindo `depot_coordinates`.

### 3.7 GasFlow Server

- `server-app/src/main/security.ts`: `STRICT_TLS_OPTIONS = { rejectUnauthorized: true }`; nenhum uso de `rejectUnauthorized:false` encontrado.
- `server-app/src/main/probe.ts`: timeout 6s (12s overview), `MAX_BYTES`, `loginAdmin` em `/api/auth/login`, token admin de env (`GASFLOW_SERVER_ADMIN_TOKEN`) ou `safeStorage`, credenciais nunca atravessam IPC.
- `server-app/src/main/ipc.ts`: allowlist `IPC_CHANNELS` (`server:status`, `server:overview`, `server:diagnostics`, `server:config:get/set`, `server:auth:status/login/logout`); validação de payload de login sem logar valores.
- `server-app/src/main/index.ts`: `contextIsolation: true`, `nodeIntegration: false`, `webSecurity: true`, `will-navigate` restrito, `setPermissionRequestHandler` negando, `setPermissionCheckHandler` negando.
- `server-app/src/main/config-file.ts`: default `baseUrl: 'https://127.0.0.1'`; `allowSelfSigned` ignorado.
- `%APPDATA%\gasflow-server\server-config.json`: `{"baseUrl": "https://127.0.0.1"}`.
- Backend `core/server_overview.py`: somente leitura; Prometheus/node-exporter com `scope=wsl2`; serviços via `prometheus/up`; banco via `SELECT 1` medido; backups via `BACKUP_DIR/status.json` (senão `unknown`); containers explicitamente sem health via socket Docker; `measured_at`/`source`/`scope` nos modelos.

### 3.8 Home Server / Zrok / backups

- `docker-compose` ativo: `gasflow-home-server` com `docker-compose.prod.yml`, `docker-compose.homeserver.yml`, `docker-compose.home-server.yml`.
- Caddy: `GASFLOW_LAN_IP=192.168.0.147`, `GASFLOW_EDGE_CIDR=172.30.0.0/24`; proxy preserva `X-GasFlow-Client-IP` e remove `X-Forwarded-For` (detalhes no Caddyfile).
- `.env` / `deploy/home-server`: scripts de backup oficial, sincronização SSD, restauração/verificação, watchdog Zrok, health. Tarefas agendadas verificadas conforme seção 3.1.
- Zrok: reserva/URL públicas preservadas; processo `zrok` PID 10704; `GasFlow Official Zrok Share` Running.
- Logs históricos do backend: `RuntimeError: schema PostgreSQL fora do Alembic head; execute o gate de deploy` (restarts antigos); estado atual healthy.

### 3.9 Community Scripts

- Pesquisa em `https://community-scripts.org/`: 885 scripts, 2,1M instalações, 28 categorias; foco Proxmox VE e Incus (containers/VMs Linux).
- Candidatos úteis *se* houver futuramente host Proxmox/Incus (somente após inspeção do script no GitHub e autorização): Docker, Portainer CE / Arcane (gestão Docker), Kopia / PG Back Web (backup), Tailscale / NetBird / Pangolin (acesso remoto), Scrutiny / Prometheus/Grafana stack / Uptime Kuma (monitoramento), AdGuard Home / Unbound (DNS — **não alterar DNS sem autorização**).
- No host Windows atual não se aplica; nenhuma instalação ou alteração de rede/firewall/DNS/proxy foi feita.

---

## 4. Riscos transversais identificados

1. **Duplicidade de conexão WhatsApp**: serviço com fallback `wwebjs` + Painel WebView + Baileys; risco de duas sessões/dispositivos e confusão operacional. Precisa de remoção controlada e preservação das sessões Baileys atuais (`BAILEYS_AUTH_DIR/primary`, `secondary`).
2. **TLS interno**: não afrouxar validação; corrigir confiança da CA/endereço e validar retorno para `https://192.168.0.147`/`gasflow.home`. Caddy/Zrok não podem ser duplicados.
3. **Dados reais ausentes**: catálogo público vazio e coordenadas do depósito não configuradas; qualquer tela deve mostrar estado vazio/“não configurado”, nunca dado inventado.
4. **Rotas/mapas**: sem OSRM ativo e sem coordenadas reais do depósito, qualquer ETA/rota atual seria aproximada. Antes de prometer rota real, disponibilizar provedor e validar dados OSM de Icoaraci/Belém-PA.
5. **Mudanças em produção**: exigem backup verificado + restore de teste + rollback + autorização; gate Alembic do backend deve permanecer.
6. **IA custo zero**: manter `AI_ZERO_COST_ONLY=true` e `AI_ALLOW_PAID_MODELS=false`; qualquer novo provedor só após verificação de gratuidade e autorização. Não reintroduzir Ollama.
7. **Settings legados no Desktop**: campos de Ollama e `waWebPanel` ligado localmente podem mascarar comportamento real; migrar com cuidado no código, não editando arquivo do usuário silenciosamente.

---

## 5. Plano proposto de ondas (após aprovação da Onda 1)

| Onda | Objetivo | Entregáveis principais | Critérios de aceite |
|---|---|---|---|
| 1 | Diagnóstico (esta) | Relatório + matriz + evidências | Aprovado pelo dono |
| 2 | WhatsApp 100% Baileys + Contas & Conexão única | Remover `whatsapp-web.js`/`puppeteer`, `wa-web-panel`, `WhatsAppWebPanelPage`, flag e IPC; contas primary/secondary com QR/pairing/status/logout/reconexão; UI de conversas/contatos/mídia/status conforme suporte real Baileys; corrigir credencial `secondary` | Testes unitários/integração; duas contas conectam sem WebView; nenhum resquício de `wwebjs`/Puppeteer |
| 3 | Desktop experiência própria | Splash → health do backend → login → app autenticado; logout → login; deep links/rotas protegidos; single instance; modo local e central | Testes Desktop + build empacotado; sem bypass de login |
| 4 | IA custo zero consolidada | Limpar settings/UI legados (Ollama), melhorar mensagens de erro/quota/status; validar cadeia OpenRouter gratuita e limites; testes de fail-closed | Nenhuma chamada paga/IA local; teste de status real e erro claro |
| 5 | Site e Vendas Online | Módulo interno de operação comercial + “Configurações → Integrações → Site GasFlow” (conectividade/API/monitoramento); backend como fonte única de catálogo/estoque; SEM dados inventados | Rotas protegidas por RBAC; catálogo vazio honesto; testes |
| 6 | Mapas e Central de Despacho | Consolidar mapas em “Central de Despacho — GasFlow” sem perder recursos; configurar depósito com localização real validada; integrar roteamento real (OSRM/Valhalla/GraphHopper) com dados verificáveis de Icoaraci/Belém-PA (OSM/Overpass/Nominatim/IBGE) | Nenhuma rua/coord inventada; rotas reais quando houver dados; testes de regressão |
| 7 | GasFlow Server | Corrigir endereço/TLS com CA interna confiada (sem `rejectUnauthorized:false`), manter reserva Zrok/URL; validar camada admin (auditoria, RBAC, confirmação, locks, timeout, sem terminal); expor indicadores com fonte/horário/validade | App conecta com TLS estrito; indicadores reais; auditoria verificável |
| 8 | Home Server + Community Scripts + backups | Validar backup/restore atual, remover duplicidades de tarefas com autorização; documentar/recomendar ferramentas Community Scripts sem instalar sem inspeção/autorização | Backup verificado + restore de teste; nenhuma mudança de rede sem autorização |
| 9 | Homologação final | Testes completos, evidências, relatório final com 25 itens (IMPLEMENTADA/TESTADA/HOMOLOGADA/PUBLICADA/BLOQUEADA/PENDENTE), commits na `main` | Tudo comprovado por testes/logs; sem pendências escondidas |

---

## 6. Pendências de verificação (antes/durante Ondas 2–9)

- Confirmar se há migração Alembic pendente no PostgreSQL atual (gate no próximo deploy) e registrar último backup/restore drill.
- Validar binding/firewall do Caddy em `192.168.0.147:443` (retornou 000 pela máquina local, enquanto `127.0.0.1:443` respondeu 200).
- Verificar conteúdo real de `BAILEYS_AUTH_DIR` das contas `primary`/`secondary` e origem da credencial ausente da conta `secondary`.
- Confirmar se há dados reais disponíveis para catálogo/estoque e para coordenadas oficiais do depósito (depende de informação do dono).
- Avaliar se há host Proxmox/Incus para eventual uso de Community Scripts; caso contrário, manter ferramentas atuais.
- Confirmar versão instalada do Desktop (`%LOCALAPPDATA%\Programs\GasFlow Desktop`) vs build do repositório antes de publicar mudanças.
