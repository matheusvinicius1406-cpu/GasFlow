# GATES DE SEGURANÇA E PRIVACIDADE — GASFLOW

**Data:** 30/12/2026 · **Base:** `d5fb51c4` + working tree local (sem commit).
**Regra geral:** nenhum gate está aprovado por esta auditoria. Gate só abre com
decisão humana formal do proprietário, registrada com data/responsável e
evidências anexadas; aprovação de um gate não aprova outro. O default é
**fechado**.

## 1. Painel de gates

| Gate | Objeto | Status atual | Bloqueia | Responsável pela decisão |
|---|---|---|---|---|
| **Gate A** | Voz remota (Gemini Live/Google ou outro provedor externo de áudio/transcrição) com dados reais | **FECHADO / BLOQUEADO** | Ligar `GEMINI_LIVE_ENABLED`/`GEMINI_LIVE_ALLOW_SANDBOX` ou enviar áudio/transcrição real a provedor externo | Proprietário + apoio jurídico/privacidade |
| **Gate B** | Pipeline de voz local (Faster-Whisper + Piper) com dados reais | **FECHADO / BLOQUEADO** | Usar áudio real de clientes/entregadores no pipeline local em produção | Proprietário |
| **Gate C** | Telefonia real (SIP/PBX/gateway de voz) | **FECHADO / BLOQUEADO** | Expor `telephony/bridge.py` ou conectar tronco SIP/PBX real | Proprietário + responsável de infraestrutura |
| **Gate M** | Marketing / Tráfego Pago | **NÃO INICIADO / FORA DO ESCOPO** | Implementar campanhas, rastreamento, públicos ou gasto automatizado | Proprietário |
| **Gate R** | Mudança em produção/infraestrutura e release | **NÃO APROVADO** | Deploy, alteração de Caddy/Zrok/DNS/portas/firewall/containers/volumes/banco/backups, rotação de segredo sem plano | Proprietário + operação |
| **Gate S** | Cadeia de suprimentos / dependências | **PENDENTE** | Declarar release seguro sem SCA/hashes/SBOM | Proprietário + engenharia |
| **Gate P** | **PIX real** (cobrança, confirmação automática, estorno, conciliação via PSP/instituição) | **FECHADO / BLOQUEADO** | Usar PIX real, PSP real, estorno ou conciliação automática sem cumprir os 15 critérios | Proprietário + apoio jurídico/financeiro |

## 2. Gate A — Voz remota com dados reais

**Estado no código:** `GEMINI_LIVE_ENABLED=false` e
`GEMINI_LIVE_ALLOW_SANDBOX=false` por padrão; provider Gemini Live é
`FREE_SANDBOX_ONLY`; sem fallback pago, sem Ollama, sem provedores pagos. O
WebSocket `/audio/voice/call` foi endurecido (`GFS-SEC-002`), mas isso **não**
autoriza envio de dados reais a provedor externo.

**Evidência atual:** homologação anterior (`HOMOLOGACAO-VOZ-2026-12-30.md`) e
benchmarks foram realizados em bancada sintética. `gemini-live-1` foi funcional
em 3 turnos sintéticos (WER 0/0,182/0,208; primeiro áudio 249–272 ms; barge-in
e function calling), mas consta como **FUNCIONAL MAS NÃO HOMOLOGADO**;
`gemini-4-live` teve timeout no VAD manual; `gemini-live-duplex-1` foi rejeitado
no BidiGenerateContent; `gemini-transcribe-live-1` não implementado. Isso é
evidência técnica de bancada, não aprovação para dados reais.

**Critérios mínimos para abrir (todos obrigatórios):**

1. Aprovação escrita do proprietário definindo finalidade, escopo (tenant único
   `COMPANY_TENANT_ID`), canais e limite de uso; registro em ata/ticket.
2. Avaliação jurídica/privacidade LGPD: base legal, aviso aos titulares,
   necessidade/proporcionalidade, dados sensíveis, direitos dos titulares,
   transferência internacional e resposta a incidentes.
3. Contrato/DPA do provedor com região, suboperadores, retenção, uso para
   treinamento e exclusão confirmados por escrito (não presumir “grátis = sem
   treinamento”).
4. Controles técnicos: ticket WS efêmero (não token de sessão em query string),
   autorização `ai.use` real (já corrigida), limites de mensagem/áudio (já
   corrigidos), logs sem áudio/transcrição, retenção/expurgo definidos,
   kill switch e monitoramento de custo/uso.
5. Suíte adversarial de prompt injection/ferramentas (`GFS-SEC-013`) aprovada e
   aprovação humana obrigatória para ações sensíveis (já existente, revisar).
6. Teste controlado com dados sintéticos em ambiente de homologação, incluindo
   falha de rede, timeout, abuso de permissão e auditoria; evidências anexadas.
7. Decisão formal final do proprietário registrada abaixo.

**Decisão do proprietário:** `[ ] Aprovado  [ ] Rejeitado  [ ] Adiado` —
data/responsável/condicionantes: ______________________________

## 3. Gate B — Pipeline de voz local com dados reais

**Estado no código:** Faster-Whisper `base` int8 e Piper `pt_BR-faber-medium`
foram homologados apenas como componentes em bancada sintética (WER médio ~0,233
e RTF ~0,132 nos testes; roundtrip total ~0,812 RTF / 3,5–5,8 s por turno).
Kokoro foi lento (RTF ~1,613); Vosk falhou build no Python 3.14; Fish hospedado
é pago/sem chave e local inviável no ambiente.

**Critérios mínimos para abrir:**

1. Decisão do proprietário sobre usar áudio real no Home Server/desktop e sobre
   retenção (default: não gravar áudio; transcrição apenas em memória).
2. Teste de capacidade no hardware real (CPU/GPU, latência, concorrência,
   memória) e plano de degradação/limite de fila; não derrubar backend/entrega.
3. Licenças de modelos/voices (Piper/Whisper) e política de atualização; origem
   e integridade dos artefatos de modelo.
4. Logs sem áudio/transcrição/PII; consentimento/aviso quando houver gravação ou
   uso de voz de cliente; controles de acesso por tenant/usuário.
5. Teste de abuso (payload grande, áudio malformado, repetição, ficheiros
   temporários) e verificação de que arquivos temporários são removidos.
6. Aprovação formal do proprietário registrada abaixo.

**Decisão do proprietário:** `[ ] Aprovado  [ ] Rejeitado  [ ] Adiado` —
data/responsável/condicionantes: ______________________________

## 4. Gate C — Telefonia real

**Estado no código:** `backend/app/application/telephony/bridge.py` é uma
máquina de estados em memória para eventos `call.started`/`call.audio`/
`call.ended`/`call.dtmf`; **não há rota de rede exposta** nesta revisão, mas
também não há autenticação própria, limite de payload/base64, timeout de sessão
por chamada ou allowlist de números/tenant (`GFS-SEC-012`). Teste existente
cobre apenas máquina de estados.

**Critérios mínimos para abrir:**

1. Desenho de integração com gateway SIP/PBX aprovado, com autenticação forte
   por tronco (mTLS ou segredo rotacionável), validação de origem e rejeição de
   chamadas não autorizadas.
2. Limites: tamanho/taxa de mensagens e áudio, timeout de inatividade, máximo de
   chamadas concorrentes, estado persistido/recuperável, `call_id` imprevisível.
3. Isolamento por tenant/conta e allowlist de números/rotas comerciais;
   auditoria sanitizada de eventos (sem áudio/conteúdo sensível por padrão).
4. Consentimento/aviso de gravação e retenção conforme LGPD e regras
   aplicáveis de telecomunicações; contrato do provedor SIP/telefonia.
5. Testes de abuso (chamada forjada, flood de áudio, DTMF malicioso, troca de
   `call_id`), teste de carga e revisão de logs.
6. Aprovação formal do proprietário registrada abaixo.

**Decisão do proprietário:** `[ ] Aprovado  [ ] Rejeitado  [ ] Adiado` —
data/responsável/condicionantes: ______________________________

## 5. Gate M — Requisitos para Marketing / Tráfego Pago (futuro)

**Status:** não implementado nesta missão. Nenhum código, campanha, pixel,
webhook de anúncio, público ou gasto foi criado/alterado. O objetivo deste
bloco é definir requisitos e gates **antes** de qualquer implementação futura.

### Requisitos funcionais/segurança mínimos

- **Escopo:** manter tenant único `COMPANY_TENANT_ID`; não transformar em SaaS
  multiempresa. Definir quais dados de pedidos/clientes podem alimentar
  relatórios de campanha e com qual minimização.
- **Feature flag e kill switch:** tudo desligado por default
  (`MARKETING_ENABLED=false`), com limite de gasto diário/mensal e aprovação
  humana antes de publicar campanha ou aumentar orçamento.
- **Segredos:** credenciais de Meta Ads/Google Ads/etc. somente em
  cofre/secret manager do ambiente, nunca no repositório, frontend, logs ou
  prompts de IA; rotação e escopo mínimo por conta.
- **Privacidade/LGPD:** base legal e finalidade documentadas; aviso de
  privacidade atualizado; consentimento para cookies/rastreamento quando
  exigido; opt-out; não enviar dados sensíveis (saúde, financeiro detalhado,
  CPF, endereço completo, telefone) para públicos personalizados sem avaliação
  jurídica e contratual; avaliar pixels/Google Fonts/CSP e transferência
  internacional.
- **Integridade:** relatórios de gasto/conversão devem ser somente leitura e
  auditáveis; webhooks de plataformas de anúncio devem ter assinatura/token e
  idempotência; nenhum endpoint público de escrita sem autenticação/rate limit.
- **Aprovação humana:** criação/alteração de campanha, criativos, orçamento,
  públicos e integrações de conversão exigem aprovação explícita e registro de
  auditoria; sem autoexecução por LLM/agente nesta fase.
- **Dados em IA:** prompts/relatórios de marketing não podem expor PII de
  clientes a provedores sem o Gate A/avaliação de provedores; usar dados
  agregados/anonimizados sempre que possível.
- **Fornecedores:** DPA/termos, região, suboperadores, retenção e política de
  dados de cada plataforma de anúncio/tracking devem passar pelo checklist de
  `PROVIDER-PRIVACY-MATRIX.md`.
- **Testes:** testes de autorização/tenant, rate limit, webhook assinado,
  limites de orçamento, feature flag/kill switch e E2E apenas com contas/dados
  sintéticos; plano de resposta a incidente/gasto excessivo.

### Critérios de abertura do Gate M

1. Escopo e métricas aprovados pelo proprietário; análise jurídica/privacidade
   concluída; DPA/termos dos provedores arquivados.
2. Design de arquitetura revisado (feature flag default off, segredos em cofre,
   aprovação humana, limites de gasto, auditoria, minimização de dados).
3. Implementação revisada por segurança com testes sintéticos e SCA/secret
   scanning no CI.
4. Aprovação formal registrada; início em piloto com limite de gasto e revisão
   antes de escalar.

**Decisão do proprietário:** `[ ] Autorizado iniciar design  [ ] Bloqueado` —
data/responsável/condicionantes: ______________________________

## 6. Gate R — Mudanças em produção, infraestrutura e release

- Esta missão **não** alterou produção/Home Server, Caddy, Zrok, Cloudflare,
  DNS, portas, firewall, containers, volumes, banco ou backups.
- Antes de qualquer deploy: revisar `git diff`, rodar suíte completa/CI, resolver
  ou aceitar formalmente achados abertos, ter backup verificado e plano de
  rollback, confirmar `ENVIRONMENT=production`, `DEBUG=false`, segredos fortes e
  cofre, revisar CORS/CSP/HSTS e headers no proxy, e registrar aprovação.
- Toda inspeção de infraestrutura deve ser somente leitura e limitada ao
  necessário; nenhuma alteração de Caddy/Zrok/DNS/firewall deve ser feita sem
  janela e aprovação.

## 7. Gate S — Cadeia de suprimentos e dependências

- Status: **pendente**. `pip-audit` não estava disponível no venv de CI e não
  houve varredura SCA com rede/registro nesta janela; `requirements.txt` do
  backend tem pacotes sem pin e sem hashes.
- Antes de declarar release seguro: gerar lock/constraints com hashes, executar
  `pip-audit`/Trivy/npm audit/gitleaks/Semgrep, revisar CVEs, gerar SBOM e
  aprovar atualizações; manter actions fixadas por SHA e permissões mínimas
  (já corrigidas em `ci.yml`, `e2e.yml`, `build-push.yml`).

## 8. Registro de decisões humanas

| Gate | Decisão | Data | Responsável | Evidência/condicionantes |
|---|---|---|---|---|
| A | Bloqueado (default) | 30/12/2026 | Auditoria Security Master | Nenhuma aprovação formal recebida; manter flags false |
| B | Bloqueado (default) | 30/12/2026 | Auditoria Security Master | Apenas componentes homologados em bancada sintética |
| C | Bloqueado (default) | 30/12/2026 | Auditoria Security Master | Ponte sem rota exposta; falta autenticação/limites |
| M | Fora do escopo/não iniciado | 30/12/2026 | Auditoria Security Master | Apenas requisitos definidos; nenhum código |
| R | Não aprovado | 30/12/2026 | Auditoria Security Master | Sem deploy/commit/push; mudanças locais apenas |
| S | Pendente | 30/12/2026 | Auditoria Security Master | SCA/ferramentas externas não executadas |

**Assinaturas/aceite do proprietário (preencher antes de qualquer ativação):**
______________________________________________  Data: ____/____/______


## Gate P — PIX real (criado em 2026-12-31)

**Status:** **FECHADO**. Detalhamento completo dos 15 critérios, evidências e
status por critério em `docs/payments/PIX-SECURITY-GATES.md`.
Resumo: 3 critérios comprovadamente atendidos em escopo local/sintético
(máquina de estados, conformidade BR Code local, proteção de chaves/RBAC),
6 parciais e 6 não atendidos (PSP/custos/adapter/liquidação/conciliação/
aprovação formal). Nenhum gate é aberto automaticamente; abertura exige decisão
humana formal registrada com data, responsável e evidências.

**Decisão do proprietário:** `[ ] Aprovado  [ ] Rejeitado  [ ] Adiado` —
data/responsável/condicionantes: ______________________________

