# MODELO DE AMEAÇAS — GasFlow

**Data:** 30/12/2026 · **Commit:** `d5fb51c4` · **Produto:** tenant único default,
P13 e água 20 L.
**Método:** revisão de código e configuração + modelo de ativos/fronteiras de
confiança + STRIDE por superfície. Não houve pentest nem acesso à produção.

## 1. Ativos e classificação

| Ativo | Sensibilidade | Impacto se comprometido |
|---|---|---|
| Sessões/tokens de operador/admin | Alta | Acesso administrativo/financeiro; fraude; vazamento de PII |
| Credenciais de serviço (WhatsApp, agente, impressora, relay) | Alta | Envio de mensagens, leitura de pedidos, telemetria falsa |
| Chaves JWT / cifra de credenciais / segredos de webhook | Crítica | Forja de sessão, decifrar credenciais, falsificar pagamentos/alertas |
| Banco de clientes/pedidos/endereços/CPF | Alta (PII) | Golpes, exposição de titulares, dano reputacional/LGPD |
| Localização e provas de entrega | Alta (PII) | Rastreio indevido, exposição de rotina de clientes/entregadores |
| Conversas WhatsApp e dados de IA | Alta (PII/confidencial) | Exposição de conversas, prompt injection, decisões indevidas |
| Dados financeiros/PIX | Crítica | Fraude de pagamento, inconsistência contábil |
| Backups, banco e volumes do Home Server | Crítica | Perda total/integridade do negócio |
| Segredos locais `.env*` e cofres | Crítica | Acesso a serviços e dados |

## 2. Atores e capacidades

| Ator | Capacidade típica | Objetivo/motivação |
|---|---|---|
| Cliente público anônimo | Acessa formulários/catálogo/rastreio com token próprio | Fazer pedido, abusar de spam/rate limit, testar IDOR/SSRF |
| Usuário autenticado de baixo privilégio (DRIVER/VIEWER) | Sessão válida sem permissões administrativas/IA | Escalar privilégio, acessar dados de outro tenant/entregador, usar voz/IA indevidamente |
| Operador/gerente interno | Permissões operacionais/financeiras/integrações | Acesso indevido, exfiltração de dados, erro operacional, conta comprometida |
| Admin/plataforma | Privilégio alto, inclusive `integration.write` | Abuso de confiança/SSRF, configuração insegura, vazamento de segredos |
| Atacante externo | Rede/internet, phishing, credenciais vazadas | Tomar conta, explorar API/webhook/SSRF/XSS, ransomware |
| Fornecedor/provedor externo | Processa dados enviados pela configuração | Retenção/treinamento, suboperadores, indisponibilidade, vazamento |
| Serviço interno comprometido (WhatsApp/relay/agente/impressora) | Credencial de escopo restrito | Movimento lateral, escrita cruzada de tenant/conta |
| Insiders/máquina local comprometida | Acesso ao disco/processo do desktop/servidor | Ler `.env`, banco, cofre, sessão em memória |

## 3. Fronteiras de confiança

1. Internet/Zrok → Caddy → nginx/frontend → backend (borda TLS, logs, IP confiável).
2. Navegador/Electron (renderer sandboxed) → bridge IPC/backend (tokens, CSP).
3. App Driver → backend/relay (Keychain, cleartext bloqueado, token de relay).
4. Backend → banco/Redis/volumes/backups (rede interna, segredos de ambiente).
5. Backend → serviços internos (WhatsApp, agente, impressora, relay) via
   credenciais de escopo restrito.
6. Backend/agente → sites externos e provedores de IA/PSP/WhatsApp/Meta
   (saída de rede; validação anti-SSRF em integrações; gates de IA).
7. Chamadas públicas/webhooks → backend (assinatura HMAC, rate limit, honeypot).
8. CI/CD → GitHub/Registry/deploy (actions pinadas, permissões de token).

## 4. Ameaças por superfície (STRIDE resumido)

### 4.1 Autenticação, sessão e JWT
- **Spoofing**: forjar JWT — mitigado por HS256 com segredo ≥32 bytes em
  produção (`resolve_jwt_secret` falha fechado; fallback de dev só fora de
  produção), `alg` exato, `exp` obrigatório, validação de sessão/usuário/
  membership no banco a cada request. Risco residual: força/rotação do segredo
  depende da configuração de produção (não inspecionada); ausência de MFA.
- **Elevation**: refresh roubado/reuso — mitigado por refresh opaco rotativo com
  detecção de reuso e revogação de sessão; logout revoga por `sid`. Rate limit
  de login por conta+IP com lockout e mensagens genéricas reduz brute force.
- **Info disclosure**: enumeração de usuário/tenant — mitigada por mensagens
  genéricas e validação de membership; `/auth/audit` e `/ai/audit` restritos e
  limitados (corrigido).
- **Porta dos fundos**: `must_change_password` bloqueia rotas fora da allowlist
  no servidor; `CreateUserRequest` agora exige senha mínima de 8 com letra e
  dígito (recomendação mais forte registrada para decisão do proprietário).

### 4.2 Autorização, RBAC, tenant e IDOR
- **Elevation/IDOR**: permissões vêm do banco via membership/role; `require_*`
  aplicados por rota; `validate_account_scope`/tenant da credencial impedem
  escrita cross-tenant; `is_platform_admin` explícito para tenants globais.
- **Voz**: antes concedia `ai.use` fabricado a qualquer autenticado; corrigido
  para propagar permissões reais e recusar papéis sem `ai.use`/`admin.*`
  (`GFS-SEC-002`). Ainda depende de ferramentas do orquestrador respeitarem
  `ToolIdentity` (política existente).
- **Auditoria de IA**: `/ai/audit` exigia apenas autenticação; corrigido para
  `ai.use` + limite máximo (`GFS-SEC-005`).
- **Residual**: admin não-bootstrap do tenant `default` ainda atende heurística
  `is_platform_admin` (já documentado no código como risco residual a substituir
  por flag explícita). Sem multiempresa comercial no escopo atual.

### 4.3 APIs públicas, uploads e entrada
- **Tampering/abuso**: pedidos públicos com idempotência, honeypot,
  consentimento LGPD, rate limit por telefone/IP; tracking por token opaco e
  limite; catálogo sem dados internos.
- **Upload**: provas de entrega leem até `MAX_UPLOAD_BYTES+1`, validam imagem/
  tamanho/quantidade e gravam com caminho relativo resolvido sob a raiz de provas
  (`is_relative_to`/parents). Tipos/limites por entrega.
- **Path traversal**: fallback SPA usava prefixo textual e podia servir arquivo
  de diretório irmão com mesmo prefixo; corrigido com `Path.is_relative_to` e
  teste (`GFS-SEC-001`). Exclusão de prefixos SPA agora exige segmento completo.
- **DoS**: limites de payload em schemas Pydantic e rate limit por bucket;
  webhooks/`request.body()` e WebSockets de realtime não têm limite explícito de
  bytes (residual P3; colocar limite no proxy/ASGI).
- **CSRF**: API baseada em Bearer (imune a CSRF clássico); modo cookie do
  frontend está desligado e exigirá SameSite + checagem de Origin/double-submit.

### 4.4 Integrações e SSRF
- **SSRF**: `test-connection` fazia GET server-side para URL configurável com
  redirecionamentos automáticos e encaminhamento de credenciais; corrigido com
  validação de esquema (http/https, sem userinfo), bloqueio de IPs
  privados/loopback/link-local/reservados por padrão, validação de cada hop de
  redirect e credenciais apenas no mesmo origin (`GFS-SEC-006`). Flag
  `INTEGRATION_ALLOW_PRIVATE_NETWORK=1` só para laboratório/testes.
- **Residual**: DNS rebinding entre resolução e conexão não é eliminado por
  validação de URL; recomenda-se proxy de saída/egress allowlist ou fixar IP
  resolvido. Integrações continuam disponíveis a admin/gerente (confiança alta).
- **Credenciais**: `auth_config` cifrado AES-256-GCM, chave fora do repo, redação
  na API; token de import por integração em hash; credencial de agente com lease
  curto e `no-store`. Rotação de chave suportada por chaves anteriores.

### 4.5 Webhooks e pagamentos
- **Spoofing de webhook**: PIX, WhatsApp Cloud e alertas validam HMAC/segredo em
  tempo constante e falham fechado (503) sem segredo configurado.
- **Residual PIX**: sem timestamp/anti-replay explícito; idempotência por status
  `PENDING` limita efeito, mas recomenda-se validar valor/tenant e janela de
  tempo. WhatsApp Cloud: segredo lido no import (mudança exige restart) e sem
  limite explícito de tamanho de corpo; compensar no proxy.
- **WhatsApp**: tenant resolvido pela conta (`primary`), não pelo payload; conta
  revogada não processa; gateway interno com chave em tempo constante e
  `ALLOW_INSECURE_AUTH` só fora de produção quando ligado.

### 4.6 IA, agentes, prompt injection e voz
- **Prompt injection (direta/indireta)**: entradas de cliente/WhatsApp podem
  tentar instruir o modelo. Mitigações existentes: `policy_gate` de custo zero e
  bloqueio de provedor pago; allowlist de ferramentas por agente; verificação de
  `ai.use`/permissão/role da ferramenta; `MAX_TOOL_ROUNDS`; ações sensíveis só
  via proposta com hash de argumentos, expiração e aprovação humana atômica;
  auditoria sem conteúdo de prompt. **Não foi executada avaliação adversarial
  dedicada** — status parcial/não testado (`GFS-SEC-013`). Recomenda-se suíte de
  prompt injection (incluindo injeção indireta em texto de pedido/mensagem),
  validação de saída e princípio de menor privilégio nas ferramentas.
- **Voz remota**: bloqueada para dados reais (`GEMINI_LIVE_ENABLED=false`,
  `GEMINI_LIVE_ALLOW_SANDBOX=false`), `FREE_SANDBOX_ONLY`, sem fallback pago/Ollama.
  WebSocket corrigido (`GFS-SEC-002`); token ainda trafega em query string por
  limitação do browser (mitigado por logs sem query no Caddy; recomendação:
  ticket efêmero de uso único). Telefonia real exige Gate C: o adapter atual não
  tem autenticação/limite de payload e mantém estado em memória — não expor antes
  de endurecer e autenticar o gateway SIP/PBX.

### 4.7 Frontend, mobile e desktop
- **XSS/roubo de sessão (web)**: modo padrão guarda access+refresh em
  `localStorage`; CSP do shell SPA permite `'unsafe-inline'` em script/style para
  o splash. Um XSS bem-sucedido exfiltra a sessão (`GFS-SEC-008`). Desktop seguro
  e mobile usam cofres fora do renderer/localStorage. Recomendação: habilitar
  modo cookie httpOnly (contrato backend + SameSite/Origin), endurecer CSP com
  hash/nonce do splash e remover resíduos legados.
- **Mobile**: sem cleartext/trust-all, `allowBackup=false`, tokens em
  Keychain/Keystore, fila offline sem tokens e com posse por motorista. Ressalva:
  dispositivo com root/malware pode comprometer o Keystore; política de pinning
  não foi aplicada (CA interna pública é confiada).
- **Desktop**: sandbox/contextIsolation/webSecurity ativos, navegação restrita,
  `safeStorage` para segredos, credenciais por dispositivo (sem chave global no
  Home Server). Atualizações assinadas/rollback não foram auditados em detalhe.
- **Headers**: adicionado `Permissions-Policy` (câmera/pagamento/USB bloqueados;
  microfone/geolocalização só self) e mantidos CSP/HSTS em produção/nosniff/
  frame-ancestors. `'unsafe-inline'` do shell SPA permanece como residual aceito
  documentado.

### 4.8 Banco, backups, retenção e infraestrutura
- **Acesso direto**: Postgres/Redis não publicados no Compose de produção
  revisado; containers sem `privileged`/`docker.sock`; banco operacional e
  `.env*` ignorados pelo Git; histórico consultado para `.env*` não retornou
  commits. Backups com identidade fora do repo e destino externo.
- **Residual**: política única de retenção/eliminação por categoria não
  homologada (ver DATA-FLOW); restauração de backup não testada nesta auditoria;
  acesso ao Home Server/backup real não foi inspecionado (limitação de escopo).
- **Configuração local**: `backend/.env` local tem `DEBUG` ligado (arquivo
  ignorado, não rastreado) e existem `.env` locais com segredos — não são
  vazamento de repositório, mas exigem higiene/rotação se a máquina for
  compartilhada (`GFS-SEC-011`).

### 4.9 Cadeia de suprimentos e CI/CD
- **Actions**: fixadas por SHA completo nos workflows revisados; adicionadas
  permissões mínimas `contents: read` no topo de `ci.yml`, `e2e.yml` e
  `build-push.yml` (job de build mantém `packages: write` para push no GHCR)
  (`GFS-SEC-010`).
- **Dependências**: frontend/whatsapp/mobile/agent têm lockfiles; backend usa
  `requirements.txt` com várias versões não fixadas e sem hashes; não há SCA
  automático (`pip-audit`/Trivy/npm audit) no CI revisado (`GFS-SEC-009`).
  Nenhum CVE foi declarado sem varredura — status não testado.
- **Segredos**: quick_scan encontrou candidatos apenas em testes/docs/scripts/
  fixtures e arquivos locais ignorados; TLS de fixture é autoassinado sintético
  (`GFS-SEC-015`). Gitleaks/Semgrep não estavam disponíveis no ambiente.

## 5. Principais casos de abuso priorizados

1. **DRIVER/VIEWER usando voz/orquestrador** (corrigido): permissão fabricada
   permitia acionar agente de voz; agora exige `ai.use` real e bloqueia
   `must_change_password`.
2. **SSRF via integração** (corrigido com residual de DNS rebinding): gerente
   poderia apontar `base_url` para metadata/loopback e ler fragmentos em
   título/tabelas; agora bloqueado por padrão e redirects validados.
3. **Roubo de sessão web via XSS** (aberto P2): tokens em localStorage + CSP com
   inline; Desktop/mobile não afetados; mitigar com cookie httpOnly/CSP forte.
4. **Prompt injection em atendimento** (parcial): ferramentas allowlisted e
   aprovação humana limitam dano; falta avaliação adversarial e proteção contra
   injeção indireta em conteúdo de pedido/mensagem.
5. **Vazamento de segredo local** (aceito com ressalva): `.env*` locais
   ignorados, mas presentes no disco; histórico sem commits desses caminhos;
   manter cofre/higiene e rotacionar se houver suspeita.
6. **Dependência vulnerável** (não testado): sem SCA no CI; adicionar varredura
   contínua antes de release.
7. **Voz remota/telefonia com dados reais** (bloqueado por gate): manter
   `GEMINI_LIVE_ENABLED=false`/`ALLOW_SANDBOX=false` até aprovação humana formal;
   não expor telefonia sem autenticação/limites.

## 6. Premissas e limitações

- Modelo baseado no código/config do commit; não valida estado efetivo do Home
  Server, rede, firewall, DNS, containers, backups ou banco de produção.
- Supõe que segredos de produção são únicos, fortes e rotacionados, e que o
  acesso ao host/cofre é restrito — não verificado nesta auditoria.
- Supõe que provedores externos só são ativados pelo proprietário com avaliação
  contratual/DPA; matriz de provedores registra o que falta confirmar.
- “Não foram encontrados indícios” não equivale a “não existe vulnerabilidade”.

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## Atualização 2026-12-31 — Superfície PIX / Rust

Detalhamento em `docs/payments/PIX-THREAT-MODEL.md`. Principais ameaças e
mitigações atuais: webhook forjado (HMAC/503/401), replay (`event_id` + inbox +
status PENDING), valor/moeda/recebedor/tenant divergentes (400 sem confirmar),
timestamp expirado (janela configurável), corpo gigante (413), vazamento de
chave/documento (DTO mascarado + RBAC), transição inválida (máquina de estados),
estorno PIX local (409), BR Code malformado (validador TLV/CRC/limites + vetores
Python/Rust), acesso ao núcleo Rust (loopback + token de serviço fail-closed).
Riscos residuais: sem liquidação comprovada via PSP real; `POST /payments/` ainda
aceita `amount` do cliente; estado Rust em memória; sem SCA/CI Rust; conciliação
entre `payments` legado e financeiro FASE 8 pendente.
