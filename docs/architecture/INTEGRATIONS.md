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

## Critérios para adicionar integração

1. Documentação oficial e data de consulta registradas
   (modelo em [marketing/INTEGRATIONS_MATRIX.md](../marketing/INTEGRATIONS_MATRIX.md)).
2. Tokens apenas no backend, criptografados em repouso.
3. Renovação e revogação implementadas.
4. Webhooks idempotentes e verificados por assinatura.
5. Rate limit e retentativa com backoff.
6. Testes com provider mockado (padrão já usado na IA).
7. Aprovação/orçamento explícitos quando houver gasto.
