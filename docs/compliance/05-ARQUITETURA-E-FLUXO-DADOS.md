# 05 — Arquitetura e Fluxo de Dados

**Data:** 2026-12-17

## 1. Componentes

| Componente | Papel | Banco/armazenamento | Comunicação |
|---|---|---|---|
| Backend FastAPI (`backend/`) | API REST, domínio, auth/RBAC, LGPD, auditoria | PostgreSQL (prod) / SQLite (dev, Desktop) | REST `/api`, `/api/v1`, raiz legada |
| Frontend (`frontend/`) | Painel web (SPA) | `localStorage` (tokens, tema, cadastro pendente) | REST + WebSocket |
| Desktop (`desktop/`) | Electron com backend + WhatsApp + agente locais | SQLite no `userData`, `settings.json`, `secrets-store` | HTTP local + IPC |
| Driver PRO (`mobile/`) | App Android do entregador | Keystore (tokens), AsyncStorage (consentimento/fila), cache de comprovante | REST + WebSocket + relay |
| WhatsApp (`whatsapp/`) | Baileys (canal não oficial) | SQLite `app.db`/`gasflow_whatsapp.sqlite3`, `BAILEYS_AUTH_DIR`, uploads | API backend com `X-GasFlow-Key` |
| Agente (`agent/`) | Impressão RAW/etiquetas | — | REST com token de serviço |
| Relay (`relay/`) | Recebe telemetria de localização | Memória (stateless) | WS/REST autenticado |
| Caddy | TLS na LAN (CA interna) | — | Proxy reverso |
| zrok | Túnel público | Externo | HTTPS |
| Prometheus/Grafana | Métricas/monitoramento | — | `/metrics` protegido |
| IA | Copilot, WhatsApp, renomeador | Tabelas `ai_*` | Provedores externos via `AIPrivacyGuard` |

## 2. Fluxos por finalidade

### 2.1 Cliente / pedido / entrega
`Cliente` → WhatsApp (Baileys) ou painel ou IA → Backend → `clients`, `orders`,
`order_items`, `payments`, `receivables`, `inventory`, `stock_movements` →
`DeliveryRecord` → `Driver PRO` recebe rota → executa ações → comprovante
(`proof_data` + arquivo re-codificado sem EXIF em `GASFLOW_PROOF_DIR`) →
painel/relatórios.

### 2.2 WhatsApp
`Mensagem` → serviço WhatsApp (Baileys) → persiste SQLite local (contatos,
preferências, campanhas, envio) → sincroniza com backend (`X-GasFlow-Key`) →
`whatsapp_conversations`/`whatsapp_messages`. Retenção configurável (default
7 dias) via serviço de retenção. Sessão em `BAILEYS_AUTH_DIR`.

### 2.3 Localização e rastreio
`Driver PRO` → `POST` de localização (janela `driver.work_hours.*`) → se fora
da janela: 403 e **nada persistido** → senão `driver_location_history`
(append-only) + upsert `driver_locations` → evento realtime → painel.
Link público: token opaco com `tenant`, `driver`, `exp`, `epoch`; resposta sem
PII; revogação por bump de epoch (410).
Retenção: purge de posições com mais de 90 dias no boot do backend.
Comprovantes podem carregar coordenadas somente se a leitura de GPS for válida
(≤100 m e ≤2 min).

### 2.4 IA
Texto do painel/WhatsApp → orquestrador multi-provedor → `AIPrivacyGuard`
(substitui PII detectável e bloqueia resíduo em modelo de privacidade estrita)
→ provedor externo. `ai_usage_events` guarda metadados de uso, não prompt.
`ai_audit_log`/`ai_tool_executions` guardam argumentos redigidos.
Provedores externos recebem texto do prompt (ver `14`).

### 2.5 Geocoding
Endereço/contato → backend → Nominatim/Overpass (OpenStreetMap), ViaCEP,
BrasilAPI, PontoFato → `geocode_cache` (rua) → coordenadas para rota/mapa.
Isso envia endereço (dado pessoal) a terceiros.

### 2.6 Navegador (frontend)
- `index.html` carrega **Google Fonts** (`fonts.googleapis.com`/`gstatic.com`).
- Mapas Leaflet carregam **tiles de `tile.openstreetmap.org`** direto no
  navegador (IP do usuário vai ao OSM).
- Tokens de sessão/refresh ficam em `localStorage`.
- Sem cookies HTTP, sem analytics, sem pixels de publicidade identificados.

### 2.7 Atualização do app
Driver PRO consulta manifestos em GitHub Pages
(`matheusvinicius1406-cpu.github.io/GasFlow/...`) e baixa APK por HTTPS.

## 3. Terceiros e pontos de saída

| Destino | Dado que sai | Origem | Finalidade |
|---|---|---|---|
| WhatsApp/Meta (via Baileys) | telefone, mensagens, mídia | serviço WhatsApp | Entrega de mensagens |
| Provedores de IA | prompt (texto sanitizado) | backend | Geração de respostas |
| Nominatim/Overpass | endereço/rua/CEP | backend | Geocodificação |
| ViaCEP/BrasilAPI/PontoFato | CEP/endereço | backend | Fallback de CEP |
| `tile.openstreetmap.org` | IP, coordenadas de visualização | navegador | Mapas |
| Google Fonts | IP, user agent | navegador | Tipografia |
| zrok | tráfego HTTPS do servidor | túnel | Acesso público |
| GitHub Pages | IP do app | Driver PRO | Manifesto de atualização |
| Relay (Fly/outro) | posição do entregador, token | Driver PRO/Desktop | Telemetria |
| PSP (se configurado) | dados de pagamento | backend | Cobrança (default `mock`) |
| Servidor SMTP (se configurado) | e-mail | backend | Notificações (revisar) |

## 4. Controles de borda observados

- Caddy com TLS interno na LAN; `X-GasFlow-Client-IP` confiável só de proxies
  listados em `CLIENT_IP_TRUSTED_PROXIES`.
- CORS restrito por `CORS_ORIGINS` (defaults locais; produção via env).
- Security headers (`X-Content-Type-Options`, `X-Frame-Options`, CSP, HSTS em
  produção).
- Rate limit por rota (login, mutation, read, admin, driver, public).
- `/metrics` fechado por padrão; `/docs` fechado em produção por padrão.
