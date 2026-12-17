# 13 — Fornecedores, Operadores e Compartilhamento

**Data:** 2026-12-17
**Aviso:** papéis abaixo são **proposta técnica** baseada em quem decide
finalidades/meios e quem opera sob instruções. Confirmar com contratos e
revisão jurídica. A identidade do controlador é `[PENDENTE DE CONFIRMAÇÃO PELO
RESPONSÁVEL]`.

## 1. Controlador e operadores (proposta)

- **Controlador:** a pessoa física/jurídica que opera a revenda de gás e
  decide finalidades (cadastro, entrega, marketing). `[PENDENTE DE
  CONFIRMAÇÃO PELO RESPONSÁVEL]`.
- **GasFlow (software):** se operado pela própria empresa, é meio próprio; se
  licenciado/hospedado por terceiro, o terceiro pode ser operador.
- **Operadores típicos:** provedores de hospedagem/túnel, serviço de WhatsApp
  (Baileys não é parceiro oficial da Meta — ver risco), provedores de IA, APIs
  de geocodificação, provedor de pagamentos (quando configurado), provedor de
  backup/armazenamento, ferramentas de monitoramento.
- **Não presumir** que todo fornecedor é operador: provedores de IA/mapas podem
  atuar como controladores independentes conforme seus termos — avaliar cada um.

## 2. Inventário de terceiros que recebem ou podem receber dados

| Fornecedor/serviço | Dados transmitidos | Finalidade | Onde é usado | País/região (provável) | Papel proposto | Base/contrato | Status de verificação |
|---|---|---|---|---|---|---|---|
| WhatsApp / Meta (via Baileys) | telefone, mensagens, mídia, metadados | Mensageria | `whatsapp/` | EUA/global | Terceiro/operador do canal (canal não oficial) | Termos do WhatsApp; risco de bloqueio | **Não verificado nesta sessão** |
| OpenRouter | prompt sanitizado | IA | `openrouter_provider.py` | EUA | Operador/controlador conforme termos | Termos OpenRouter | Pendente ler termos/retenção |
| Groq | prompt sanitizado | IA | `multi_provider` | EUA | idem | idem | Pendente |
| Google Gemini | prompt sanitizado | IA | `gemini_provider.py` (default desligado) | EUA | idem | idem | Pendente |
| SambaNova | prompt sanitizado | IA | `samba_provider` (default desligado) | EUA | idem | idem | Pendente |
| Z.AI | prompt sanitizado | IA | `zai_provider` (default desligado) | China/global | idem | idem | Pendente |
| Cohere | prompt sanitizado | IA | `cohere_provider` (trial) | Canadá/EUA | idem | idem | Pendente |
| Hugging Face | texto de contatos/renomeador (opt-in) | IA | `huggingface_provider.py` | EUA | idem | Termos HF | Pendente |
| Cloudflare Workers AI | prompt sanitizado | IA | `cloudflare_provider.py` (default desligado) | Global | Operador | Termos CF | Pendente |
| OpenStreetMap / Nominatim | endereço/rua/CEP | Geocodificação | `infrastructure/geocoding` | Reino Unido/UE | Controlador/operador público | Política de uso OSM | Pendente |
| Overpass API | rua/bbox | Geocodificação | `overpass` | Alemanha/UE | Público | Política de uso | Pendente |
| ViaCEP | CEP | Endereço | `viacep` | Brasil | Público | — | OK |
| BrasilAPI | CEP | Endereço | `brasilapi` | Brasil | Público | — | OK |
| PontoFato | CEP/endereço | Geocodificação | `pontofato` | Brasil | Público | — | Pendente |
| Tiles OSM (`tile.openstreetmap.org`) | IP + coordenadas de visualização | Mapas | Navegador (`DriverMap`) | Reino Unido/UE | Público | Política OSM | ✅ identificado |
| Google Fonts | IP + user agent | Tipografia | `frontend/index.html` | EUA | Terceiro | Política Google | ✅ identificado; recomendar auto-hospedagem |
| zrok (`*.shares.zrok.io`) | tráfego HTTPS do servidor | Túnel público | `docker-compose.homeserver.yml`, `mobile/endpoints.ts` | EUA | Operador de rede | Termos zrok | Pendente |
| GitHub Pages | IP do app, versão | Manifesto de update | `mobile/src/logic/updateManifest.ts` | EUA | Provedor de hospedagem | Termos GitHub | Pendente |
| Relay (Fly.io ou host configurado) | posição do entregador, token | Telemetria | `relay/`, `mobile/endpoints.ts` | Provável EUA | Operador | Verificar deploy | Pendente |
| PSP (Gerencianet/PagSeguro/Mercado Pago — default `mock`) | dados de pagamento | Cobrança | `core/config.py` | Brasil | Controlador/operador | Contrato PSP | Só se ativado |
| SMTP (se configurado) | e-mail | Notificações | backend | A definir | Operador | — | Verificar se ativo |
| Hospedagem/Home Server | todos os dados | Infraestrutura | Host local | Brasil (físico) | Operador | — | Confirmar localização |

## 3. Regras obrigatórias com fornecedores

1. Antes de contratar/ativar: checklist `internal/procedimentos/novo-fornecedor.md`.
2. Verificar política de privacidade, retenção, uso para treinamento (IA),
   subprocessadores e localização.
3. Preferir provedores sem retenção de prompt ou com possibilidade de desligar
   uso para treinamento.
4. Contrato/DPA quando o fornecedor for operador, com instruções, segurança,
   incidentes e devolução/eliminação.
5. Não usar Ollama (removido da operação).
6. Manter esta matriz atualizada quando uma integração for ativada.

## 4. Riscos específicos

- **Baileys** é canal não oficial; a sessão pode ser bloqueada e a conexão usa
  servidores do WhatsApp. Manter consentimento/transparência e caminho oficial
  (Cloud API) já previsto no código.
- **IA:** prompts podem conter PII mesmo após redação; revisar `AIPrivacyGuard`
  e limites. Não enviar senhas, tokens, documentos ou fotos.
- **Geocoding:** enviar endereço a terceiros é compartilhamento; informar na
  política e avaliar auto-hospedagem.
- **Google Fonts / tiles OSM:** carregados pelo navegador; IP do usuário exposto.
