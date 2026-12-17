# 02 — Inventário de Dados e Sistemas

**Data:** 2026-12-17
**Método:** leitura de código (`backend/app/infrastructure/repositories/*_model.py`),
compose, scripts e inspeção **somente leitura** dos bancos locais encontrados.
**Limite:** o banco de produção no Home Server e os backups externos **não**
foram acessados nesta sessão. O inventário de produção deve ser confirmado no
host antes de qualquer migração.

## 1. Armazenamentos encontrados (locais e configurados)

| Identificador | Motor | Caminho / serviço | Conteúdo observado (2026-12-17) | Ambiente | Classificação |
|---|---|---|---|---|---|
| `gasflow_core` (legado: `gasflow`) | PostgreSQL | Home Server / compose prod | Fonte de verdade operacional (não acessado) | Produção | Confidencial/Restrita |
| `gasflow_lab` | PostgreSQL | `docker-compose.homeserver.lab.yml`, `.env.lab` | Homologação/lab | Lab | Confidencial |
| `gasflow_e2e_core` | PostgreSQL | `docker-compose.e2e.yml` | Dados sintéticos de teste | E2E | Pública/interna |
| `backend/gasflow.db` | SQLite | máquina de desenvolvimento | **83 tabelas; 8.585 clientes; 1 usuário admin** | Desenvolvimento | **Restrita (PII real)** |
| `gasflow.db` (raiz) | SQLite | raiz do repo | 0 bytes, vazio | — | — |
| `desktop gasflow.db` | SQLite | `%AppData%/gasflow-desktop/gasflow.db` (na raiz de evidência: `desktop/data/app.db`) | Base local do Desktop | Produção local (Desktop) | Restrita |
| WhatsApp `gasflow_whatsapp.sqlite3` (legado `app.db`) | SQLite | `DATA_DIR` / `WA_DB_PATH` | `whatsapp/data/app.db` local: 13 tabelas, **8.590 contatos**; sessão Baileys em `BAILEYS_AUTH_DIR` | Produção local/serviço | Restrita |
| Sessão WhatsApp (Baileys) | Arquivos | `BAILEYS_AUTH_DIR/{accountId}` (`creds.json` + chaves Signal) | Credenciais de sessão | Produção | **Restrita** |
| Uploads/mídia WhatsApp | Arquivos | `WA_UPLOADS_DIR` (allowlist) | Mídias recebidas/enviadas | Produção | Confidencial |
| Comprovantes (foto/assinatura) | Arquivos | `GASFLOW_PROOF_DIR` (default `var/proofs`) | Imagens re-codificadas, sem EXIF | Produção | Confidencial |
| Backups | Arquivos/volume | `backups_data:/app/backups`; SSD externo (`deploy/home-server/backup-ssd.sh`) | Dumps PG/DB + manifestos; GPG opcional por chave | Produção | Restrita |
| Redis | Redis | compose (`redis:6379`) | Rate limit, aprovações, pub/sub realtime | Produção | Interno (sem dados permanentes de negócio) |
| Logs | stdout/arquivo do container | backend/serviços | Método, rota sanitizada, status, duração, request_id, **client_ip**; erros | Produção | Interno (IP = dado pessoal) |
| Cache de geocoding | PostgreSQL `geocode_cache` | backend | Endereços/ruas e coordenadas (cache) | Produção | Confidencial |
| Dados IBGE | PostgreSQL `cnefe_endereco`, `logradouro_face`, `logradouro_no` | backend | Malha oficial (dado público) | Produção | Pública |
| GitHub Pages | Externo | `mobile/src/logic/updateManifest.ts` | Manifesto de atualização do APK (sem PII) | Produção | Pública |
| zrok / relay | Externo | `GASFLOW_PUBLIC_BASE_URL`, `mobile/src/logic/endpoints.ts` | Túnel e telemetria de localização em trânsito | Produção | Confidencial |

## 2. Categorias de dados pessoais por tabela (backend)

| Tabela | Dados pessoais | Titulares | Observação |
|---|---|---|---|
| `clients` | nome, telefone, telefone secundário, e-mail, endereço completo, referência, observações, CEP, lat/lng, `marketing_status`, nome importado | Clientes, potenciais clientes | Base do CRM |
| `client_addresses` | endereço, CEP, lat/lng | Clientes | Múltiplos endereços |
| `orders` | `client_codigo`, `address_snapshot` (endereço/telefone), `notes` | Clientes | Snapshot histórico |
| `order_items` | produto/quantidade/valor (sem PII direta) | Clientes (indireto) | Fiscal |
| `payments` | valor, método, `notes`; `payment_methods.holder_document` (documento do titular do cartão/PIX) | Clientes | **Documento financeiro** |
| `receivables` | `customer_codigo`, valores | Clientes | Fiscal |
| `delivery_drivers` | nome, telefone, placa, `document` (CPF/CNH), `username`, `password_hash` (bcrypt), status | Entregadores | **Documento de identificação** |
| `delivery_records` | `customer_name`, endereço completo, lat/lng, `proof_data` (fotos/assinatura), `notes`, `failure_notes` | Clientes | Comprovantes em arquivo + metadados |
| `driver_locations` | última latitude/longitude/precisão/velocidade/direção | Entregadores | Upsert único |
| `driver_location_history` | histórico de posições | Entregadores | Purge de 90 dias no boot |
| `route_stop_records` | `customer_name`, `customer_phone`, `address_snapshot` | Clientes | |
| `whatsapp_conversations` / `whatsapp_messages` | telefone, conteúdo das mensagens, `raw_payload`, rascunho | Clientes e contatos WhatsApp | Retenção configurável (default 7 dias) |
| `whatsapp_automation_*` | nome/telefone/texto da mensagem | Clientes | |
| `automation_executions` | `customer_nome`, `customer_phone`, `message_text`, `error_message` | Clientes | |
| `site_leads` | e-mail, nome, telefone, mensagem, origem | Visitantes/leads | Sem retenção definida (lacuna) |
| `referrals` | `referred_name`, `referred_phone`, tokens de convite | Clientes indicados | |
| `ai_conversations` / `ai_messages` | conteúdo de prompts/respostas | Operadores e possivelmente clientes | Retenção configurável (`AI_HISTORY_RETENTION_DAYS=30`), sem rotina de expurgo localizada (lacuna) |
| `ai_audit_log` / `ai_tool_executions` | argumentos redigidos, metadados; pode conter PII residual | Operadores/clientes | Sanitização parcial |
| `auth_users` | username, e-mail, display_name, `password_hash` (bcrypt) | Administradores, atendentes | |
| `auth_audit_log` | actor, IP, user agent, before/after JSON, detalhes | Operadores, clientes (via LGPD) | **Pode conter PII em before/after** — revisar |
| `auth_sessions` / `operator_jwt_refresh_tokens` / `driver_refresh_tokens` | tokens, IP, user agent, validade | Usuários/entregadores | Credenciais |
| `driver_sessions` / `auth_qr_challenges` | device name, app_installation_id, status | Entregadores | |
| `service_credentials` | hash da chave, prefixo, escopos | Serviços | Segredo |
| `geocode_cache` / `contact_jobs` | endereços/ruas, contatos importados (.vcf) | Clientes/contatos | |
| `print_jobs` | payload ESC/POS (pode conter nome/endereço) | Clientes | |
| `imported_orders` | dados brutos do pedido importado | Clientes | |
| `coupons` / `coupon_redemptions` | vínculo a clientes | Clientes | |
| `system_settings` | configurações; pode conter URLs/chaves? | — | Revisar se guarda segredo |
| `integrations` / `sync_logs` | configurações e logs de integração | — | Revisar |

> `clients` não tem campo CPF. `delivery_drivers.document` e
> `payment_methods.holder_document` são os únicos documentos identificados.
> Não há coleta de dado biométrico nem de reconhecimento facial.

## 3. Fluxos de dados (resumo)

```
Cliente/WhatsApp/Web/App
  → WhatsApp (Baileys) / Backend FastAPI / Frontend / Driver PRO
  → PostgreSQL (core) + SQLite WhatsApp + arquivos de comprovante + Redis (efêmero)
  → Painel/Desktop (operadores) / App entregador / Relay (telemetria)
  → Terceiros: provedores de IA, Nominatim/Overpass/ViaCEP/BrasilAPI/PontoFato,
    tiles OSM (navegador), Google Fonts (navegador), zrok, GitHub Pages
  → Retenção/descarte: purge 90d localização; retenção WhatsApp; backup/expurgo
```

**Fluxo crítico de localização:** Driver PRO → backend `/driver/location*`
(ou relay) → `DriverLocationService.ingest_batch` (bloqueia fora da janela de
trabalho; grava `driver_location_history` + upsert `driver_locations`) →
painel/WebSocket/`/public/tracking/{token}` (sem PII) → purge de 90 dias.

**Fluxo crítico de IA:** Painel/WhatsApp → orquestrador → `AIPrivacyGuard`
(substitui PII e bloqueia resíduo em modo estrito) → provedor externo
(OpenRouter/Groq/Gemini/SambaNova/Z.AI/Cohere; Hugging Face opcional).

## 4. Dados em dispositivos

| Dispositivo | Dados | Proteção observada |
|---|---|---|
| Android (Driver PRO) | tokens (Keystore via storage seguro), consentimento (AsyncStorage), fila offline, cache de comprovante em `cache/proofs` | `allowBackup=false`; Keystore para tokens; **cleartext HTTP habilitado no manifest** (risco em LAN) |
| Desktop Electron | `gasflow.db`, `settings.json`, `secrets-store`, `whatsapp-data`, `baileys_auth`, sessão | Segredos fora do renderer; banco SQLite local sem criptografia em repouso aparente (lacuna) |
| Navegador (painel) | tokens de sessão/refresh em `localStorage`, tema, cadastro pendente do convite | **localStorage = risco XSS**; CSP restritiva; sem cookies HttpOnly |

## 5. Sistemas auditados

- Backend FastAPI (`backend/app`) e migrations Alembic.
- Frontend React/Vite (`frontend`).
- Driver PRO React Native (`mobile`).
- Desktop Electron (`desktop`).
- Serviço WhatsApp Baileys (`whatsapp`).
- Agente (`agent`), relay (`relay`), scripts de deploy/backup (`deploy/home-server`, `scripts/home-server`).
- Compose de produção, lab, E2E e Home Server.
- Bancos SQLite locais e Migrations; PostgreSQL de produção não acessado.
