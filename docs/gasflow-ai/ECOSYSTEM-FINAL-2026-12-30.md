# GasFlow AI — Ecossistema (estado em 2026-12-30)

## 1. Orquestrador central

Um único `AIOrchestrator` (`backend/app/application/ai/orchestrator/orchestrator.py`) coordena:
Intent Router, Agent Registry, Context Builder, Policy Gate, Tool Executor, Approval Manager, Execution Audit, Session Manager (persistente por tenant/usuário/conversa), idempotência e reconciliação.

## 2. Agentes registrados (11)

supervisor, sales, support, orders, inventory, finance, logistics, drivers, manager, procurement, voice.
Cada um tem intenções, ferramentas permitidas (allowlist) e prompt de sistema.
Agentes não-comerciais usam `GenericAgent` (LLM + ferramentas autorizadas, best-effort).

## 3. Provedores e modelos

Catálogo central em `provider_catalog.py` / `ProviderCatalogService`. Classificações:
FREE_PRODUCTION, FREE_SANDBOX_ONLY, FREE_CONDITIONAL, TRIAL_ONLY, PAID, UNVERIFIED.
Bloqueio automático de modelos pagos. Nenhum provedor promovido a FREE_PRODUCTION sem verificação humana.

## 4. Voz (pt-BR)

- STT/TTS via `AudioGateway` (mock por padrão; whisper/piper opcionais).
- `VoiceCallSession` (`application/audio/voice_call.py`) — STT → orquestrador (agente voice) → TTS, com interrupção.
- WebSocket: `/audio/voice/call?token=...&language=pt-BR`.
- Telefonia real: preparada (chan_websocket do Asterisk), não homologada (dependência externa).
- **Atualização 30/12/2026 (benchmark/homologação real):** novos providers locais (`faster_whisper`, `piper_local`, `kokoro`), provider S2S Gemini Live fail-closed (`FREE_SANDBOX_ONLY`), integração em `VoiceCallSession` e benchmark real em `docs/gasflow-ai/HOMOLOGACAO-VOZ-2026-12-30.md`.

## 5. Canais

WhatsApp (existente, preservado), Desktop (assistente via /ai/agents), Driver (agentes autorizados), Voz (acima).

## 6. Segurança

Custo zero fail-closed, privacidade (PII minimizada antes do LLM), auditoria, retenção/expurgo (`AIRetentionService`), reconciliação de ações presas em EXECUTING (`AIReconciliationService`), permissões explícitas por ferramenta, aprovação humana para ações sensíveis.

## 7. Testes

`test_ai_orchestrator_sales.py` (30), `test_ai_provider_catalog.py` (15), `test_voice_call_session.py` (2), `test_generic_agent_invoke.py` (1). Ruff e import de `app.main` OK.

## 8. Adições desta continuação

- Voz: VAD por energia (detect_speech), acumulação de chunks (accumulate_chunk/flush_buffer), processamento contínuo (process_stream), guarda de concorrência (_busy), interrupção efetiva.
- Telefonia: TelephonyBridge (application/telephony/bridge.py) com máquina de estados (ringing/active/transferred/ended), DTMF para transferência humana, áudio via base64. Adaptador de protocolo, testável sem infraestrutura real.
- Testes: test_telephony_bridge.py (2).

## 8. Bloqueios externos

- Credenciais de provedores gratuitos (Gemini Live etc.) não configuradas.
- Telefonia real (SIP/PBX/operadora) não disponível sem custo adicional.
- Nenhum provedor promovido a FREE_PRODUCTION (exige verificação humana).
- Secrets de release mobile/Windows ausentes (herdado).
