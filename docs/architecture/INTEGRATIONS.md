# Integrações Externas

Estado **real** das integrações no repositório. Nenhuma integração de redes
sociais ou anúncios existe hoje — isso é território do módulo Marketing.

## Operacionais no código

| Integração | Mecanismo | Evidência | Observação |
|---|---|---|---|
| WhatsApp (não oficial) | Baileys | `whatsapp/src`, `infrastructure/whatsapp` | canal não oficial; anti-ban |
| WhatsApp Cloud API | Graph API oficial | `infrastructure/whatsapp_provider/cloud_api_adapter.py` | `graph.facebook.com/v21.0` (configurável) |
| IA | OpenAI-compatível / Ollama / HF | `infrastructure/ai/*` | provider factory + null |
| Geocoding | Nominatim/Overpass + cache + IBGE | `infrastructure/geocoding`, `test_contacts_overpass.py` | respeitar políticas de uso |
| Roteamento | Haversine ou OSRM self-hosted | `infrastructure/routing`, `docker-compose.osrm.yml` | flag `ROUTING_PROVIDER` |
| PIX | BR Code/QR local | `qrcode`, `Pillow`, `finance/payments` | não é gateway; gera payload |
| Impressão | RAW no Windows via agente | `agent/`, `printing/` | requer Windows |
| Alertas | Alertmanager → backend | `alerts_webhook.py` | Bearer secret |
| Rastreio na nuvem | Relay | `relay/app/main.py` | Python |
| E-mail de leads | nenhum provedor | `leads.py` só persiste | sem envio |

> **Importante para o Marketing:** o adapter oficial da Meta já existe e já
> fala Graph API. Ele é a base técnica para reaproveitar OAuth/tokens/HTTP no
> novo módulo — porém hoje ele só cobre **mensagens** do WhatsApp, não
> publicação em Instagram/Facebook nem Marketing API.

## Ausentes (não inventar)

- Instagram/Facebook content publishing.
- Meta Marketing API (Ads).
- Google Ads API.
- TikTok Business API.
- CRM externo, e-mail marketing, SMS.
- E-commerce / marketplace.

## Segurança das integrações de revendas (Sprint de finalização)

- **Token de importação (`X-Integration-Token`)**: o banco guarda apenas o
  hash SHA-256 (`import_token_hash`, único) e o prefixo de 10 caracteres
  (`import_token_prefix`). O token completo aparece só na criação e na
  rotação; listagem/GET nunca o devolvem. `POST /integrations/import` compara
  o hash em tempo constante (`hmac.compare_digest`) e recusa integração
  inativa. Migration: `b3e7f1a5c9d2`.
- **Credenciais do site (`auth_config`)**: persistidas cifradas em repouso com
  AES-256-GCM, formato versionado `enc:v1:<key_id>:<base64url>` (nonce de 12
  bytes + tag). A chave vem de `INTEGRATION_AUTH_CONFIG_KEY` (base64 de 32
  bytes) e nunca é armazenada no banco nem no Git; `key_id` identifica a chave
  sem revelá-la. Para rotação, mova a chave antiga para
  `INTEGRATION_AUTH_CONFIG_PREVIOUS_KEYS` (lista separada por vírgula); novas
  escritas usam a chave atual e a leitura aceita as anteriores. A leitura aceita
  `dict` legado em texto claro apenas para compatibilidade durante o backfill.
  Falta da chave ou adulteração falha fechado. Migration:
  `c4f9a2b7d1e6` (backfill/downgrade; downgrade exige a chave).
- **O que o agente recebe**: `GET /integrations` não expõe `auth_config`
  (somente `has_credentials` e `credentials_encrypted`). O agente tem
  identidade própria de serviço (`AGENT_SERVICE_KEY`, escopo
  `integration.agent`, header `X-GasFlow-Key`) e usa a rota dedicada
  `GET /integrations/agent/credentials`: devolve as integrações ativas do
  tenant do serviço com `auth_config` decifrado em memória, lease curto
  (`INTEGRATION_AGENT_LEASE_SECONDS`, default 60 s) e `Cache-Control: no-store`.
  Somente a credencial de serviço com esse escopo é aceita — JWT de usuário
  não recebe o segredo. O agente guarda o lease apenas em memória e renova ao
  expirar. `POST /integrations/{id}/sync-run` e o `test-connection` aceitam a
  mesma credencial de serviço (ou usuário com `integration.write`). Falha de
  cifra/chave responde 503 (fail-closed). O runner do agente
  (`agent/src/runner.ts`) usa o lease quando `GASFLOW_AGENT_SERVICE_KEY` está
  configurada.

## Critérios para adicionar integração

1. Documentação oficial e data de consulta registradas
   (modelo em [marketing/INTEGRATIONS_MATRIX.md](../marketing/INTEGRATIONS_MATRIX.md)).
2. Tokens apenas no backend, criptografados em repouso.
3. Renovação e revogação implementadas.
4. Webhooks idempotentes e verificados por assinatura.
5. Rate limit e retentativa com backoff.
6. Testes com provider mockado (padrão já usado na IA).
7. Aprovação/orçamento explícitos quando houver gasto.

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## PIX / PSP — atualização 2026-12-31

- Nenhum PSP/instituição financeira real identificado ou integrado. `MockPixProvider` é apenas teste; `HttpPixProvider` é contrato genérico não homologado; aliases `gerencianet`/`pagseguro`/`mercadopago` não são integrações reais.
- PIX atual = BR Code estático + webhook genérico endurecido; não há cobrança dinâmica, consulta ativa, estorno real nem conciliação automática.
- Custos desconhecidos: proibido presumir API gratuita = transação gratuita; qualquer PSP pago exige aprovação prévia do proprietário.
- Prioridade: instituição que já recebe os pagamentos da distribuidora, se tiver API adequada. Ver `docs/payments/PIX-PROVIDER-COMPARISON.md` e Gate P em `docs/payments/PIX-SECURITY-GATES.md`.
- Núcleo Rust `services/gasflow-pay-core` é serviço interno experimental desligado (`PAY_CORE_ENABLED=false`), com contrato `internal/v1`; nunca expor à internet.
