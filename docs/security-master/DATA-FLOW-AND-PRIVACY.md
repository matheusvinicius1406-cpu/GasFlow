# FLUXO DE DADOS E PRIVACIDADE — GasFlow

**Data:** 30/12/2026 · **Commit:** `d5fb51c4` · **Escopo:** tenant único default,
P13 e água 20 L (P45 fora do escopo comercial).
**Aviso:** este documento é técnico e descritivo; não constitui parecer jurídico
nem garante conformidade LGPD. O proprietário deve validar bases legais,
contratos e retenção com apoio jurídico.

## 1. Princípios observados no código

- **Minimização/segregação por tenant**: repositórios e serviços recebem
  `tenant_id` explícito (`COMPANY_TENANT_ID`); identidade de serviço resolve o
  tenant pela credencial/conta, nunca pelo payload do cliente.
- **Credenciais fora do repositório**: `.env*` locais e identidades de backup
  são ignorados pelo Git; segredos de serviço ficam em hash; credenciais de
  integração cifradas com AES-256-GCM (`enc:v1:<key_id>:<payload>`).
- **Redução de dados em IA**: auditoria de IA guarda metadados (provider,
  latência, hash do prompt), não o conteúdo; prompts de voz/chat não são
  persistidos por padrão; sem gravação de áudio por padrão.
- **Logs sanitizados**: formatter redige tokens, Authorization, CPF, e-mail,
  telefone e coordenadas; Caddy apaga query string e headers sensíveis do log de
  acesso; caminhos com token público são redigidos.
- **Consentimento e rastreio**: pedido público exige `lgpd_consent`; app do
  entregador registra aceite/recusa de rastreamento GPS e só inicia GPS com
  consentimento válido.

## 2. Inventário de dados pessoais e sensíveis

| Categoria | Exemplos | Origem | Onde circula/fica | Finalidade |
|---|---|---|---|---|
| Cadastro de cliente | nome, telefone, e-mail, endereço, CPF/CNPJ (quando aplicável) | operador, WhatsApp, formulário público | PostgreSQL/SQLite (backend), serviços de pedido/entrega | pedido, entrega, cobrança, atendimento |
| Pedido/entrega | itens, valores, endereço, janela, status | operador, público, WhatsApp, integrações | banco backend, app Driver, eventos realtime | operação logística e financeira |
| Prova de entrega | foto/assinatura, GPS, horário | app Driver | armazenamento de provas + banco/metadados | comprovação de entrega |
| Conversas WhatsApp | telefone, nome, mensagens, transcrições/resumos de IA | Meta Cloud API/gateway, operador | serviço WhatsApp e banco do backend | atendimento e vendas |
| Localização do entregador | latitude/longitude, timestamp | app Driver | relay → backend/realtime; fila offline local | rastreio autorizado da entrega |
| Sessão/autenticação | access JWT, refresh opaco, IP, user-agent | login | memória/localStorage (web), Keychain (mobile), cofre SO (desktop), banco (sessões/auditoria) | autenticação, segurança, auditoria |
| Auditoria | ator, ação, recurso, resultado, IP, timestamp | backend | banco/arquivos de auditoria | segurança e rastreabilidade |
| IA/voz | texto do chat, áudio/transcrição em memória, metadados de auditoria | operador/WhatsApp/voz | memória do processo; auditoria sem conteúdo | atendimento assistido; voz (bloqueada p/ dados reais) |
| Pagamentos | txid, valor, status, dados do PSP | PSP/webhook | banco backend | conciliação PIX |
| Integrações | URL do site, credenciais do site (cifradas), pedidos importados | admin/gerente, agente | banco backend (cifrado) e agente local | sincronização de pedidos de revenda |

**Dados de menores, dados sensíveis (art. 11 LGPD) ou dados de saúde não são
coletados intencionalmente pelo produto.** Se aparecerem em texto livre de
conversa/observações, permanecem no banco operacional e herdam a retenção geral.

## 3. Fluxos principais

### 3.1 Operador/admin (web e desktop)
`navegador/Desktop → Caddy/nginx → FastAPI → banco`.
- Login emite access JWT (15 min) + refresh opaco rotativo; modo padrão web
  guarda tokens em `localStorage`; Desktop seguro usa bridge IPC/cofre do SO
  (ver `GFS-SEC-008`).
- CORS restrito a origens configuradas; CSP própria para API e para shell SPA.
- Exportações/relatórios e auditoria são protegidos por RBAC.

### 3.2 Cliente público (sem login)
`cliente → formulário público → FastAPI` (`/public/orders`, `/public/tracking`,
`/public/catalog`, `/public/signup`, `/public/contact`).
- Rate limit por telefone/IP, honeypot, idempotência (`Idempotency-Key`) e
  consentimento LGPD no pedido; tracking por token opaco, sem dados internos;
  catálogo público sem custos/estoque interno; convite de indicação com token
  opaco e limite por telefone/IP.
- Dados pessoais do pedido público entram no fluxo normal de cliente/pedido; o
  IP é resolvido por `client_ip` (só aceita header de proxy em CIDR confiável).

### 3.3 WhatsApp
- **Cloud API oficial (Meta)**: `Meta → POST /whatsapp/cloud-api/webhook` com
  validação HMAC `X-Hub-Signature-256` (`WHATSAPP_CLOUD_API_APP_SECRET`,
  fail-closed 503/403). Mensagens seguem o `MessageGateway` (dedup, rate limit,
  cliente, IA) e a resposta sai pela própria Cloud API. Tenant vem da conta
  WhatsApp (`primary`), não do payload.
- **Gateway interno (`whatsapp/`)**: autenticação por chave (`MARCOS_GAS_API_KEY`,
  comparação em tempo constante, fail-closed; `ALLOW_INSECURE_AUTH` só fora de
  produção quando explicitamente ligado). Webhooks de saída/alertas são
  assinados quando configurados.

### 3.4 IA e agentes
- Chat/automação: `FastAPI → AIOrchestrator → provider externo (allowlist de
  custo zero) ou NullProvider`. `AI_ZERO_COST_ONLY` e bloqueio de modelos pagos
  são verificados no `policy_gate`; ferramentas passam por allowlist do agente,
  `ai.use`, permissão da ferramenta e role allowlist. Ações sensíveis geram
  proposta com hash de argumentos, expiram em 24h e exigem aprovação humana com
  checagem de tenant/usuário/papel e transição atômica APPROVED→EXECUTING.
- Auditoria: metadados de execução; `GET /ai/audit` agora exige `ai.use` e
  limita a consulta a 500 registros.
- Provedores externos recebem o prompt/mensagem quando configurados; ver
  `PROVIDER-PRIVACY-MATRIX.md`. Não há garantia de “não treinamento” sem
  confirmação contratual/DPA de cada provedor.

### 3.5 Voz
- Fluxo preferencial homologado em bancada sintética: STT local (Faster-Whisper)
  + orquestrador + TTS local (Piper); áudio/transcrição em memória, sem gravação
  por padrão.
- Gemini Live: bloqueado por padrão (`GEMINI_LIVE_ENABLED=false`,
  `GEMINI_LIVE_ALLOW_SANDBOX=false`), classificação `FREE_SANDBOX_ONLY`; envio de
  áudio/transcrição a serviço externo só após Gates A/B/C e aprovação humana.
- WebSocket `/audio/voice/call`: token de sessão por query string (limitação de
  browser), valida sessão no banco, exige permissão real `ai.use`/`admin.*`,
  valida idioma/mime e limita mensagem/áudio (corrigido nesta auditoria).
- Telefonia (`application/telephony/bridge.py`): apenas adapter/estado em
  memória, sem rota de rede exposta; não usar em produção antes do Gate C.

### 3.6 Pagamentos PIX
`PSP → POST /payments/webhook/pix` com HMAC-SHA256 do corpo cru usando
`PSP_WEBHOOK_SECRET` (503 sem segredo, 401 assinatura inválida). Só confirma
pagamento `PENDING` (idempotência por status); não há timestamp/anti-replay
explícito nem vínculo de tenant/valor no webhook (residual `GFS-SEC-014`).
Saída para o PSP usa `httpx` com timeout de 30 s.

### 3.7 Integrações de revendas
- Admin/gerente cadastra integração (`/integrations`) com `base_url` validada
  (http/https, sem userinfo) e credenciais cifradas AES-256-GCM.
- `POST /integrations/{id}/test-connection` faz requisição server-side com
  guarda anti-SSRF (bloqueia loopback/privado/link-local/reservado por padrão,
  valida cada redirecionamento, não encaminha credenciais cross-origin) e flag
  explícita `INTEGRATION_ALLOW_PRIVATE_NETWORK=1` apenas para laboratório/testes.
- Agente local entrega pedidos via `/integrations/{id}/sync-run` (credencial
  `integration.agent`) ou `/integrations/import` (token por integração, hash em
  tempo constante). Credenciais para o agente saem por rota dedicada com lease
  curto e `Cache-Control: no-store`.

### 3.8 App Driver (mobile)
- Login próprio emite access/refresh (mini-JWT) e token de relay
  `v1.<payload>.<hmac>` com escopo `driver.location` e expiração curta.
- Tokens e credencial de relay ficam em Keychain/Keystore
  (`gasflow.driver.session` / `gasflow.driver.relay`), nunca em AsyncStorage.
- Fila offline guarda payloads de entrega/prova e até 500 localizações antigas
  (só poda sincronizadas); não persiste tokens; vínculo de posse por motorista
  impede adoção da fila por outra identidade.
- Android: `usesCleartextTraffic=false`, `network_security_config` sem trust-all
  (CAs do sistema + CA interna pública do Home Server), `allowBackup=false`.
- Relay/backend recebem localização somente com consentimento válido.

### 3.9 Desktop / Home Server / infraestrutura
- Desktop Electron com isolamento/sandbox, navegação restrita a origem permitida,
  abertura externa controlada e `safeStorage` para segredos; modo local gera
  credenciais de impressão/relay por instalação (sem chave global).
- Home Server: Caddy termina TLS (CA interna na LAN; Zrok no acesso público),
  sobrescreve `X-GasFlow-Client-IP` e remove headers de cadeia; logs filtram
  credenciais. Compose de produção não publica Postgres/Redis diretamente e não
  usa `privileged`/`docker.sock` nos arquivos revisados.
- Backups: scripts de backup usam arquivo de identidade fora do repositório
  (`deploy/home-server/*.identity` ignorado) e destino externo; restore não foi
  testado nesta auditoria (sem acesso ao servidor).

## 4. Retenção, eliminação e direitos

- Existe serviço de retenção de IA (`AIRetentionService`, expurgo de sessões/logs
  antigos por admin via `/ai/retention/purge`, `older_than_days`). Aplicação em
  produção não foi verificada.
- Fila offline do app limita localizações persistidas a 500 (poda apenas
  sincronizadas); ações de entrega pendentes não são podadas automaticamente
  para não perder prova de entrega.
- **Lacuna documental**: não há, neste repositório, uma tabela única e
  homologada de prazos de retenção por categoria (pedidos, conversas, provas,
  localização, logs, backups, auditoria, dados de IA). Recomenda-se definir
  prazos por categoria, rotina de expurgo/anonimização e procedimento de
  atendimento a titulares (acesso/correção/eliminação/portabilidade), com
  registro de execução.
- Backups externos podem conter dados pessoais e seguem o prazo da política de
  backup; verificar expurgo de backups e restauração segura antes de prometer
  eliminação completa.

## 5. Direitos dos titulares e incidentes (orientação)

- Pedidos de titular devem ser atendidos por canal oficial autenticado,
  preferencialmente pelo próprio admin no painel/banco com registro de auditoria;
  não há fluxo self-service de titular implementado neste código.
- Incidente com dados pessoais/segredos: revogar sessões e credenciais de serviço,
  rotacionar chaves de cifra/JWT/webhook, preservar logs sanitizados, avaliar
  necessidade de comunicação a titulares e à ANPD conforme avaliação jurídica.
- Este documento não substitui o plano de resposta a incidentes nem a avaliação
  de risco jurídico.

## 6. Transferência internacional e terceiros

- O uso de provedores externos de IA/WhatsApp/PSP/Zrok/GitHub implica tratamento
  fora do ambiente local, conforme configuração do proprietário. As regiões,
  contratos, suboperadores e políticas de treinamento **não foram verificados**
  nesta auditoria e estão listados como pendência na matriz de provedores.
- Provedores de IA gratuitos podem usar dados para treinamento conforme termos
  do provedor; por isso o envio de dados reais a IA remota permanece bloqueado
  até decisão formal e, para voz, até os Gates A/B/C.

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## 4. Atualização PIX (2026-12-31)

- **Dados PIX tratados:** chave PIX, nome/documento do titular, cidade, valor,
  descrição, TXID, BR Code/copy-paste, status, `event_id`, assinatura HMAC,
  hash SHA-256 do payload do webhook (`pix_webhook_events`), tenant e pagamento.
- **Minimização:** `GET /payments/pix` mascara chave/documento e remove
  copy-paste para não-admin (`PixConfig.to_public_dict`); admin recebe DTO
  completo por necessidade operacional. `POST /payments/pix/payload` não devolve
  a chave completa.
- **Webhook:** payload assinado com HMAC-SHA256, janela de timestamp (default
  300s), `event_id` único persistido em `pix_webhook_events` (hash do payload),
  limite 64 KiB. Segredo nunca deve ir para log/chat/repositório.
- **Núcleo Rust:** processa BR Code e metadados de pagamento em memória;
  nenhuma chamada de rede/PSP real; cliente Python desligado por padrão. Se
  habilitado no futuro, logs/métricas não devem conter chave completa/segredo.
- **Retenção/LGPD:** política de retenção de dados PIX e de `pix_webhook_events`
  não foi juridicamente validada; não há garantia de conformidade LGPD por esta
  auditoria. Nenhum dado real de titular foi usado nos testes.
