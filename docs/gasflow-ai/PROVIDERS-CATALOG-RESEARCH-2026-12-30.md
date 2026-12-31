# GasFlow AI — Catálogo Centralizado de Provedores/Modelos e Pesquisa de Voz (30/12/2026)

## 1. O que foi entregue neste ciclo

- Enumeração canônica de classificação em `app/domain/ai/provider_catalog.py`
  (`ProviderClassification`: `FREE_PRODUCTION`, `FREE_SANDBOX_ONLY`,
  `FREE_CONDITIONAL`, `TRIAL_ONLY`, `PAID`, `UNVERIFIED`).
- Serviço `ProviderCatalogService` em
  `app/application/ai/provider_catalog_service.py` que consolida as fichas
  existentes dos provedores (`build_provider_profiles`) e a allowlist de
  modelos (`MODEL_SPECS`) em uma única visão classificada.
- Endpoint somente leitura `GET /ai/catalog` (requer permissão `ai.use`),
  sem expor chaves.
- Testes em `tests/test_ai_provider_catalog.py` (15 casos) cobrindo a
  classificação de cada cenário da missão §3.2.
- Nenhum provedor novo foi integrado. Nenhuma chave foi adicionada. Nenhuma
  alteração em produção, Caddy, zrok ou Home Server.

## 2. Classificação atual dos provedores (conservadora)

| Provedor | billing_class | Classificação (sem flag de produção) | Dados reais? |
|---|---|---|---|
| OpenRouter | recurring_free | FREE_CONDITIONAL (FREE_PRODUCTION apenas com `OPENROUTER_PRODUCTION_VERIFIED`/flag humana) | Não por padrão |
| Gemini | capped_free | FREE_SANDBOX_ONLY (nível gratuito permite revisão humana) | Não |
| Groq | capped_free | FREE_CONDITIONAL | Não |
| Z.AI | capped_free | FREE_CONDITIONAL | Não |
| SambaNova | capped_free | FREE_CONDITIONAL | Não |
| Cohere | trial | TRIAL_ONLY (ou UNVERIFIED se sem validade) | Não |

Regra: apenas `FREE_PRODUCTION` recebe dados reais de clientes. A promoção para
`FREE_PRODUCTION` exige verificação humana explícita registrada em configuração
(`*_FREE_VERIFIED=true` e, para OpenRouter, confirmação de tratamento de
dados compatível). Nenhum agente pode alterar essa configuração.

## 3. Pesquisa prioritária — voz telefônica em tempo real (pt-BR)

A missão exige descobrir e homologar um modelo que atenda uma ligação
telefônica, compreenda a pessoa falando naturalmente e responda com voz
humana em português brasileiro, com interrupções naturais e acesso controlado
às funções do GasFlow. Abaixo o estado da pesquisa a partir do código e da
documentação disponível.

### 3.1 Gemini Live (candidata forte)

- Documentação: https://ai.google.dev/gemini-api/docs/live
- Capacidades documentadas: conversação de áudio em tempo real, entrada e
  saída de áudio, 70+ idiomas, 2000+ vozes predefinidas, interrupção da fala,
  uso de ferramentas, WebSocket/WebRTC.
- Restrição decisiva: o nível gratuito permite que o Google utilize
  entradas/saídas para melhoria dos produtos, com possível revisão humana.
  Os termos dizem para não enviar informações pessoais, confidenciais ou
  sensíveis para serviços não pagos.
- Classificação atual: `FREE_SANDBOX_ONLY`.
- Ações pendentes de homologação:
  1. Confirmar disponibilidade real do modelo para a conta/região/API.
  2. Confirmar limite gratuito, sessões simultâneas e RPM.
  3. Confirmar funcionamento sem cadastro de cartão.
  4. Testar fala em pt-BR com vozes masculina/feminina.
  5. Testar chamadas de ferramentas (tools) em pt-BR.
  6. Medir latência, reconhecimento, qualidade de voz e interrupção.
  7. Usar apenas dados e áudios sintéticos até provar modalidade compatível.
  8. Não colocar chamadas de clientes reais nesse nível gratuito.

### 3.2 Gemini Live Duplex

- Avaliar full-duplex (escutar enquanto fala), interrupção, backchannels,
  latência, limites simultâneos, adequação ao pt-BR, restrições de uso
  contínuo.
- Documentação informa limitações de sessões simultâneas e que não é indicado
  para aplicações sempre ligadas. Diferenças de desempenho/qualidade entre
  idiomas.
- Não selecionar como padrão sem teste real em pt-BR.

### 3.3 Gemini Transcribe Live

- Avaliar transcrição contínua, áudio telefônico 8 kHz, PCM 16 kHz,
  detecção de idioma, pontuação, números/telefones/endereços/nomes de ruas,
  vocabulário personalizado, latência.
- É modelo de transcrição (retorna texto), não agente completo de
  conversação. Mesmas restrições de privacidade do nível gratuito.

### 3.4 TTS gratuito em pt-BR (candidatos)

| Modelo | Observação |
|---|---|
| microsoft/mai-voice-2.1 | Catálogo documenta suporte a pt-BR |
| microsoft/mai-voice-2.1-flash | Variante flash |
| hexgrad/kokoro-82m | Português brasileiro documentado |
| qwen/qwen3-tts-1.7b | A validar |
| heygen/heygen-voice-1-turbo:free | Sufixo `:free` não é prova de gratuidade |
| Modelos Gemini TTS | A validar preço/limites |

Para cada um verificar: preço de entrada/saída, disponibilidade permanente sem
cartão, limite gratuito, API de streaming, latência do primeiro áudio,
qualidade em pt-BR, voz masculina/feminina, pronúncia de valores em reais,
números, endereços, bairros e nomes próprios.

### 3.5 Groq

- Oferece Whisper para transcrição, mas a documentação apresenta preço por
  hora de áudio. Não presumir gratuito permanente.
- TTS documentado suporta vozes em inglês e árabe, não pt-BR. Não selecionar
  como voz do atendente em pt-BR.
- Habilitar somente se teste de conta comprovar custo zero (sem cartão,
  sem crédito, sem cobrança futura).

### 3.6 OpenRouter

- Catálogo e endpoints para TTS/STT, mas preços variam por modelo/provedor.
- Não transformar todo o catálogo em lista de modelos gratuitos. A seleção
  precisa considerar o endpoint e o provedor efetivamente utilizados.
- A guarda de preço 0 em runtime já está implementada (`ModelCatalog`).

## 4. Infraestrutura de voz já existente (reaproveitar)

- `app/domain/audio/provider.py` — interfaces `SpeechToTextProvider` /
  `TextToSpeechProvider`.
- `app/infrastructure/audio/factory.py` — resolve STT/TTS (mock/whisper/piper).
- `app/application/audio/gateway.py` — `AudioGateway`: valida mídia, transcreve
  (STT), roteia para Conversation Gateway, sintetiza resposta (TTS).
- `app/presentation/api/audio.py` — `/audio/transcribe`, `/audio/process`,
  `/audio/metrics`.
- `app/infrastructure/realtime/websocket.py` — WebSocket por canal tenant/driver.
- `app/application/ai/orchestrator/` — orquestrador multiagente com
  `AIOrchestrator`, `IntentRouter`, `SalesAgent`, `PolicyGate`, etc.

Não criar outro motor de IA. A conversação por voz deve reusar o
`AudioGateway` + `AIOrchestrator`, adicionando apenas a camada de sessão em
tempo real (WebSocket) e a integração telefônica.

## 5. Telefonia — investigação pendente

A missão pede aproveitar a infraestrutura e a linha já existentes. Hoje o
repositório não possui integração telefônica (nenhum Twilio/Asterisk/SIP/
webhook de chamada). Próximos passos:

1. Inventariar a infraestrutura telefônica existente (linha, modem, gateway
   SIP, operadora) e documentar em `docs/` sem expor segredos.
2. Escolher o transporte de áudio em tempo real (WebSocket bidirecional ou
   WebRTC) compatível com o provedor de telefonia disponível.
3. Implementar um `VoiceCallSession` que:
   - recebe áudio continuamente (stream),
   - envia para STT (ou modelo live) em pt-BR,
   - consulta o `AIOrchestrator` com acesso controlado às ferramentas,
   - sintetiza a resposta em voz (TTS) e a envia de volta,
   - suporta interrupção natural (barge-in),
   - não grava por padrão; com aviso/consentimento quando houver gravação,
   - não implementa biometria por voz.
4. Homologar com dados/áudios sintéticos antes de qualquer ativação em
   produção.

## 6. Segurança e privacidade (reforço)

- Nenhum PII de clientes para provedores `FREE_SANDBOX_ONLY`.
- Áudio bruto de ligações não pode ser enviado a provedores gratuitos que
  possam usar os dados para treinamento/melhoria/revisão humana.
- Chaves somente em variáveis de ambiente/cofre no Home Server; nunca no Git,
  frontend, logs, relatórios, prompts ou respostas.
- Áudio de uma pessoa é dado pessoal mesmo sem nome explícito.
- Sem gravação por padrão; aviso e consentimento quando houver gravação.
- Sem identificação biométrica por voz.

## 7. Pendências explícitas (não declarar 100%)

- Homologação real dos candidatos de voz (Gemini Live, TTS pt-BR) com conta
  e região — requer credenciais e rede; não realizado neste ciclo.
- Integração telefônica não existe ainda (sem provedor de telefonia
  identificado).
- Promoção de qualquer provedor para `FREE_PRODUCTION` exige verificação
  humana registrada; hoje nenhum provedor está promovido.
- Retenção/expurgo de `ai_agent_sessions` permanece pendente.
- Testes E2E de voz em tempo real não implementados.
- Atualização real de SHA pelo Dependabot ainda não observada (herdado do
  ciclo anterior).

## 8. Próximo passo recomendado

1. Configurar uma conta de teste (sem cartão) e obter uma chave de API para
   o candidato prioritário (Gemini Live) em ambiente de homologação.
2. Implementar um protótipo de recepcionista telefônica usando apenas dados
   e áudios sintéticos, reusando `AudioGateway` + `AIOrchestrator`.
3. Medir latência, reconhecimento, qualidade de voz e interrupção em pt-BR.
4. Registrar os resultados e, se aprovado, promover a classificação com
   verificação humana explícita.
