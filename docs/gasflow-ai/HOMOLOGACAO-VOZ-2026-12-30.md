# Homologação de Voz pt-BR — GasFlow (30/12/2026)

Escopo: atendimento telefônico/voz em português do Brasil, **somente soluções permanentemente gratuitas** (sem cartão, sem cobrança automática, sem trial pago, sem fallback pago, sem Ollama). Todos os testes de áudio usaram **fixtures sintéticas** (voz SAPI `Microsoft Maria Desktop`, 6 WAV 16 kHz mono PCM16, 39,695 s no total) em `backend/tests/fixtures/audio/pt_br/`. Nenhum áudio real de cliente foi enviado a provedor incompatível.

Conclusão executiva: **não existe hoje uma solução que atenda simultaneamente a todos os critérios** (tempo real, produção, permanentemente grátis, pt-BR, sem uso de dados para treino e nesta máquina sem GPU). O melhor resultado de voz S2S em tempo real é o **Gemini Live 1 (`gemini-live-1`)**, mas ele é **`FREE_SANDBOX_ONLY`** (dados do nível gratuito podem ser usados para melhorar produtos/revisão humana; limite 20 RPD/5 sessões) — **FUNCIONAL MAS NÃO HOMOLOGADO para produção**. A alternativa local 100% gratuita e sem nuvem é **Piper in-process (`pt_BR-faber-medium`, CC0) + Faster-Whisper `base` int8 (CPU)**, homologada por componente em bancada sintética, mas o pipeline em cascata é **turn-based**, sem full-duplex, com 3,5–5,8 s de latência total por turno nesta CPU.

## 1. Legenda de status

| Status | Significado neste relatório |
|---|---|
| **HOMOLOGADO** | Passou testes automatizados e benchmark real na máquina, sem bloqueio de licença/privacidade no escopo declarado (componente de voz em bancada sintética). |
| **FUNCIONAL MAS NÃO HOMOLOGADO** | Roda e foi medido de verdade, mas não atende algum critério de produção/tempo real ou falta validação humana/telefonia. |
| **APENAS EXPERIMENTAL** | Pesquisado ou parcialmente suportado, sem adaptador/benchmark conclusivo. |
| **INCOMPATÍVEL** | Não roda ou não é viável nesta máquina/stack (hardware, licença ou wheel). |
| **BLOQUEADO EXTERNAMENTE** | Depende de chave/contrato/liberação humana ou infraestrutura indisponível. |

Classificações de custo: `FREE_PRODUCTION`, `FREE_SANDBOX_ONLY`, `FREE_CONDITIONAL`, `TRIAL_ONLY`, `PAID`, `UNVERIFIED`.

## 2. Modelos avaliados — preço, licença, pt-BR, hardware e status

| Modelo | Onde roda | Preço / licença | pt-BR verificado | Hardware / viabilidade nesta máquina | Status |
|---|---|---|---|---|---|
| **Fish Audio Realtime1-Mini (hospedado)** | API Fish Audio | **PAID**: $0,00033333/s ≈ **$1,20/h**; nenhum nível gratuito verificado; sem chave FISH | Documentação só cita teste de chamadas em inglês; pt-BR **não verificado** | Nuvem; irrelevante hardware local, mas exige pagamento | **BLOQUEADO EXTERNAMENTE** |
| **Fish Audio Realtime1-Mini (pesos locais)** | Inferência local | **FREE_CONDITIONAL**: Fish Audio Community License v1.1 — uso comercial gratuito só para receita anual < US$ 500 mil (inclui afiliadas), atribuição “Built with Fish Audio”, proibido oferecer como serviço hospedado sem licença separada; licença não é OSI | Não verificado oficialmente | Exige GPU/classe superior; esta máquina tem **Intel i3-10110U 2C/4T, ~11,8 GB RAM, Intel UHD, sem NVIDIA/CUDA** → tempo real inviável | **INCOMPATÍVEL** (hardware) + **FREE_CONDITIONAL** (licença) |
| **Fish Audio S2/S3 (hospedados)** | API/planos Fish Audio | **PAID**/planos; nenhum nível gratuito verificado; sem chave | Não verificado | Nuvem | **BLOQUEADO EXTERNAMENTE** |
| **Gemini Live 1 (`gemini-live-1`)** | Google, WebSocket `BidiGenerateContent` v1beta | **Grátis no nível gratuito** (documentação oficial de preços); limites: **5 RPM, 65k TPM, 20 RPD, 5 sessões concorrentes**; conteúdo do nível gratuito pode ser usado para melhorar produtos/revisão humana → **`FREE_SANDBOX_ONLY`** | **Sim, medido**: respostas coerentes em pt-BR; `languageCode: pt-BR` suportado; WER sintético 0–0,21; vozes >2.000 em 70+ idiomas | Nuvem via WebSocket; medido nesta máquina | **FUNCIONAL MAS NÃO HOMOLOGADO** (sandbox; real, mas não produção) |
| **Gemini 4 Live (`gemini-4-live`)** | Google, `BidiGenerateContent` only | Mesmo nível gratuito/restrição de dados do Gemini → **`FREE_SANDBOX_ONLY`** | **Sim, medido** (1 fixture): transcrição/reply em pt-BR; `languageCode` suportado | Nuvem; medido nesta máquina | **FUNCIONAL MAS NÃO HOMOLOGADO** (VAD manual deu timeout; só VAD automático funcionou) |
| **Gemini Live Duplex 1 (`gemini-live-duplex-1`)** | Google, **somente Live Interactions API** (v1beta) | Nível gratuito confirmado em docs (com `store:false`), mas API diferente → **`FREE_SANDBOX_ONLY`** | Não testado | Nuvem | **APENAS EXPERIMENTAL** — `BidiGenerateContent` rejeitou no setup; falta adaptador Live Interactions |
| **Gemini Transcribe Live 1 (`gemini-transcribe-live-1`)** | Google | Nível gratuito confirmado em docs → **`FREE_SANDBOX_ONLY`** | Não implementado/testado | Nuvem | **APENAS EXPERIMENTAL** — somente STT, sem adaptador/benchmark |
| **Piper in-process (`piper-tts` 1.9.3 + `pt_BR-faber-medium`)** | Local, CPU | **FREE_PRODUCTION**: engine MIT; model card da voz declara dataset **CC0**; 22.050 Hz; ~63 MB | **Sim**: voz pt-BR; roundtrip Piper→Whisper com WER médio 0,251 (erros em palavras isoladas) | **Funciona bem nesta CPU**: carga 3,4–4,2 s (uma vez), RTF médio **0,132** (0,103–0,169), latência 0,33–1,93 s para 3,2–11,4 s de áudio | **HOMOLOGADO** como componente TTS local em bancada sintética (produção real exige validação humana/telefonia) |
| **Piper CLI (provider legado `piper`)** | Local, subprocesso por chamada | FREE_PRODUCTION | Já existente | Mais lento (RTF ~0,31–0,67 em medições anteriores); mantido só por compatibilidade | **FUNCIONAL MAS NÃO HOMOLOGADO** (não selecionado) |
| **Faster-Whisper `base` int8 (faster-whisper 1.2.1 / CTranslate2 4.9.5)** | Local, CPU | **FREE_PRODUCTION**: biblioteca MIT; modelo Whisper MIT (execução local, sem nuvem) | **Sim**: 6 fixtures; WER médio **0,233** (erros concentrados em números por extenso vs dígitos: “treze quilos”→13 kg, “cento e vinte”→120); endereços/CPF preservados nos testes | **Funciona nesta CPU**: carga 2,1 s; latência 1,98–2,72 s por fala; RTF médio **0,378** (0,229–0,516) | **HOMOLOGADO** como componente STT local em CPU (turn-based; latência fixa ~2,3 s) |
| **Faster-Whisper `tiny` int8** | Local, CPU | **FREE_PRODUCTION** (MIT) | **Não confiável**: erros graves (“Bae-Rocentro”, “Você is entrega um hoje”) | Rápido (RTF médio 0,183 em medição anterior), mas inutilizável para números/endereços | **FUNCIONAL MAS NÃO HOMOLOGADO** (precisão insuficiente) |
| **Faster-Whisper `small` int8** | Local, CPU | **FREE_PRODUCTION** (MIT) | Preciso em medição anterior | RTF médio **1,334** (>1) nesta CPU → mais lento que tempo real | **FUNCIONAL MAS NÃO HOMOLOGADO** (lento) |
| **Whisper CLI (provider legado)** | Local | **FREE_PRODUCTION** | Herdado | Subprocesso por chamada; não escolhido | **FUNCIONAL MAS NÃO HOMOLOGADO** |
| **Kokoro 82M (`kokoro-onnx` 0.7.0)** | Local, CPU (ONNX Runtime 1.32.0) | **FREE_PRODUCTION**: modelo Apache-2.0; vozes `pf_dora`, `pm_alex`, `pm_santa` funcionam com `lang="pt-br"` | **Sim**: vozes pt-BR geram áudio inteligível | **Lento nesta CPU**: carga 21,7 s; RTF médio **1,613** (1,533–1,678) → não é tempo real aqui | **FUNCIONAL MAS NÃO HOMOLOGADO** (RTF > 1 nesta CPU) |
| **Vosk small-pt** | Local | Apache-2.0 (projeto Vosk) | Não testado | Falha ao compilar/instalar wheel no Python 3.14 (`Failed to build installable wheels ... srt`) | **INCOMPATÍVEL** (build Python 3.14) |
| **Qwen3-TTS** | Local (pesos abertos) | Pesquisado como candidato; não implantado/medido neste ciclo | Não testado | Não validado nesta CPU | **APENAS EXPERIMENTAL** |
| **Outros STT/TTS/S2S do catálogo (Groq, OpenRouter, etc.)** | Nuvem | Classificação conservadora já registrada no catálogo central (`provider_catalog.py`); sem benchmark de áudio neste ciclo | Não testado | Nuvem | **APENAS EXPERIMENTAL / UNVERIFIED** para voz |

Observações de licença: pesos abertos **não** significam API gratuita; a API hospedada da Fish é paga e a licença comunitária da Fish impõe condições (receita, atribuição, hospedagem). O nível gratuito do Gemini tem restrição de uso de dados e cotas baixas — não é `FREE_PRODUCTION` sem decisão humana explícita. Nenhum provedor pago foi usado como fallback.

## 3. Documentação oficial consultada

- Gemini API — Live API (visão geral/get started): https://ai.google.dev/gemini-api/docs/live
- Gemini API — Live API capabilities (VAD, `languageCode`, tool use, modelos): https://ai.google.dev/gemini-api/docs/live-guide
- Gemini API — Live API tools/function calling: https://ai.google.dev/gemini-api/docs/live-api/tools
- Gemini API — preços e limites: https://ai.google.dev/gemini-api/docs/pricing e https://ai.google.dev/gemini-api/docs/rate-limits
- Gemini API — API reference Live (`BidiGenerateContentServerContent`, `RealtimeInputConfig`): https://ai.google.dev/api/live
- Fish Audio — termos/licença (Community License v1.1): https://fish.audio/terms/ ; documentação de produto, preços e privacidade em https://fish.audio (páginas de Realtime, pricing e privacy consultadas em 30/12/2026)
- Piper: https://github.com/OHF-Voice/piper1-gpl ; voz pt-BR `faber/medium`: https://huggingface.co/rhasspy/piper-voices/tree/main/pt/pt_BR/faber/medium (MODEL_CARD local declara CC0)
- Faster-Whisper: https://github.com/SYSTRAN/faster-whisper ; Whisper: https://github.com/openai/whisper
- Kokoro 82M: https://huggingface.co/hexgrad/Kokoro-82M (Apache-2.0; `VOICES.md` com vozes pt-BR) ; runtime: https://github.com/thewh1teagle/kokoro-onnx
- Vosk: https://alphacephei.com/vosk/

## 4. Resultados de áudio medidos (reais, sem números inventados)

Fixtures: 6 falas sintéticas pt-BR (`pedido_botijao`, `preco_botijao`, `entrega_hoje`, `atendente_humano`, `confirmar_endereco`, `pedido_repetido`), 16 kHz mono PCM16, 39,695 s. Resultados brutos em `backend/scripts/voice_benchmark/results/*.json`.

### 4.1 Faster-Whisper `base` int8 — CPU (6 fixtures)

Carga do modelo: 2,114 s; warm-up: 2,516 s.

| Fixture | Áudio (s) | Latência (s) | RTF | WER | Transcrição |
|---|---:|---:|---:|---:|---|
| pedido_botijao | 11,876 | 2,721 | 0,229 | 0,250 | “Olá, boa tarde! Quero pedir um botijão de gas de 13 kg para a rua das flores, número 120 no bairro centro.” |
| preco_botijao | 4,565 | 2,353 | 0,516 | 0,273 | “Qual é o preço do botijão de gas de 13 kg?” |
| entrega_hoje | 5,718 | 2,317 | 0,405 | 0,111 | “Preciso de um botijão de gas. Vocês entregam hoje.” |
| atendente_humano | 4,691 | 1,977 | 0,422 | 0,000 | “Quero falar com um atendente humano, por favor.” |
| confirmar_endereco | 6,666 | 2,097 | 0,315 | 0,300 | “Pode confirmar o endereço. Rua das Flores, 120.” |
| pedido_repetido | 6,179 | 2,345 | 0,380 | 0,467 | “Quero dois botijões de gas de 13 kg e um de 45 kg.” |
| **Resumo** | **39,695** | **média 2,302 / máx. 2,721** | **média 0,378** | **média 0,233** | |

Interpretação: WER é inflado por normalização de números (“treze quilos” vs “13 kg”, “cento e vinte” vs “120”) e acentos (“gas”/“gás”). Conteúdo e endereço foram preservados. Há latência fixa de ~2 s por fala; não é streaming.

### 4.2 Piper local in-process `pt_BR-faber-medium` — CPU

Carga: 4,241 s; warm-up: 0,240 s.

| Texto | Caracteres | Latência (s) | Áudio (s) | RTF |
|---|---:|---:|---:|---:|
| curto | 37 | 0,327 | 3,158 | 0,103 |
| médio | 97 | 0,762 | 6,223 | 0,122 |
| longo | 202 | 1,928 | 11,378 | 0,169 |
| **Média** | — | **1,005** | — | **0,132** |

### 4.3 Roundtrip Piper → WAV → Faster-Whisper `base` (3 casos)

| Áudio sintetizado (s) | TTS (s) | STT (s) | Total (s) | RTF pipeline | WER | Transcrição |
|---:|---:|---:|---:|---:|---:|---|
| 3,158 | 0,550 | 2,989 | 3,539 | 1,121 | 0,286 | “Olá, aqui é o atendimento do Gas Flow.” |
| 6,223 | 1,496 | 3,508 | 5,004 | 0,804 | 0,278 | “O botijão de 13 quilos custa 100 reais e a entrega é gratis até 2 km do depósito.” |
| 11,378 | 2,144 | 3,688 | 5,832 | 0,513 | 0,189 | “Entendi o seu pedido, um butijão de gas de 13 quilos para a rua das flores, número 120 no bairro centro. Posso confirmar o endereço e o oralho de entrega antes de registrar a solicitação?” |
| **Média** | **TTS RTF 0,201** | **STT RTF 0,611** | — | **0,812** | **0,251** | |

Conclusão local: o Piper é adequado para tempo real (RTF ~0,13); o Faster-Whisper base é utilizável em turnos, mas a latência total de 3,5–5,8 s por turno (sem streaming) não atende telefonia conversacional natural. Ainda assim, é a alternativa **100% local, sem nuvem, sem cartão, sem API**.

### 4.4 Kokoro 82M (`pf_dora`) — CPU

Carga: 21,689 s; warm-up: 4,784 s; latência média 10,686 s; RTF médio **1,613** (curto 1,678 / médio 1,533 / longo 1,628). Funciona, mas é mais lento que tempo real nesta CPU; não recomendado para atendimento ao vivo aqui (serviria apenas com CPU mais forte/GPU).

### 4.5 Gemini Live `gemini-live-1` — streaming PACED em tempo real (chunks de 100 ms, 1×), VAD manual (`activityStart`/`activityEnd`), `languageCode=pt-BR`, voz `Kore`

Ambiente: WebSocket oficial `BidiGenerateContent` v1beta, chave existente em `.env` (nunca impressa/gravada). Resultados de 3 turnos:

| Fixture | Entrada (s) | Setup (s) | 1º áudio após fim da fala (ms) | Recepção (s) | Áudio saída (s) | RTF saída | WER entrada | Interrompido | Erro |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| preco_botijao | 4,565 | 1,053 | 263,14 | 7,918 | 7,710 | 1,027 | 0,182 | não | — |
| pedido_botijao | 11,876 | 0,860 | 249,35 | 8,796 | 8,590 | 1,024 | 0,208 | não | — |
| entrega_hoje | 5,718 | 0,844 | 272,34 | 5,668 | 5,450 | 1,040 | 0,000 | não | — |

Transcrições de entrada:
- “Qual é o preço do botijão de gás de 13 kg?”
- “Olá, boa tarde. Quero pedir um botijão de gás de 13 kg para a Rua das Flores, número 120, no bairro Centro.”
- “Preciso de um botijão de gás. Vocês entregam hoje?”

Respostas (voz + texto):
- “Olá! O botijão de treze quilos está saindo por cento e vinte reais. Qual o seu bairro para eu consultar a taxa de entrega?”
- “Olá, boa tarde! Anotei o seu pedido do botijão de treze quilos para a Rua das Flores, cento e vinte, no Centro. Pode me confirmar seu telefone?”
- “Boa noite! Entregamos sim. Para confirmar o pedido e o prazo, qual é o seu endereço?”

**Alerta de segurança observado:** nos turnos sem ferramentas, o modelo **inventou preços** (“cento e vinte reais”/“cento e dez reais” em execuções anteriores). Isso confirma que preços/estoque/pedidos devem vir sempre de ferramentas do backend; o modelo nunca pode decidir valores.

**VAD:** com VAD automático padrão, os fixtures com pausas naturais (pedido_botijao, entrega_hoje) foram divididos: o servidor respondeu após a primeira frase e o restante do áudio gerou `interrupted: true` (medido na 1ª execução). Com VAD manual (`realtimeInputConfig.automaticActivityDetection.disabled=true` + `activityStart`/`activityEnd`), os 3 turnos foram transcritos completos e sem interrupção — por isso o provider usa VAD manual por padrão para turnos fechados.

### 4.6 Gemini Live `gemini-live-1` — function calling real (ferramentas do `VOICE_AGENT`)

- Setup com as 9 `functionDeclarations` reais geradas de `AIToolRegistry` + allowlist `VOICE_AGENT` (schema convertido para OpenAPI/Gemini).
- Fixture `entrega_hoje` (5,718 s), envio rápido (não-paced), handler stub determinístico registrando chamadas (a policy/allowlist real foi testada com `AIOrchestrator` + `AgentToolExecutor` nos testes unitários).
- Chamadas reais recebidas do modelo: `get_delivery_rules({})` e `get_product_information({"query":"botijão de gás"})`.
- Resposta final (áudio 20,32 s, texto): “As entregas no mesmo dia vão até às dezoito horas, com taxa de dez reais, ou grátis até dois quilômetros. Você poderia me informar seu endereço para eu confirmar o prazo?” — valores idênticos aos retornados pelo stub.
- Setup 0,941 s; 1º áudio após fim da entrada 1.994,27 ms (inclui ida/volta das ferramentas); recepção 22,297 s; RTF saída 1,097; WER entrada 0,000; `error: null`.

### 4.7 Gemini Live `gemini-live-1` — interrupção/barge-in real

- Sessão com VAD automático (`manual_activity=False`), pergunta longa de texto; após 1,2 s foi enviado áudio sintético de `atendente_humano` (2,749 s de envio).
- Evento `interrupted` do servidor recebido: **`true`**.
- Texto parcial antes de parar: “Nas cidades grandes, a entrega de gás começa”; áudio 108.960 bytes; sem erro. Confirma suporte real a barge-in no protocolo Bidi.

### 4.8 Gemini Live `gemini-4-live` — comparação

- **VAD manual:** `REALTIME_TIMEOUT` após 30 s (sem áudio/resposta, 1 fixture). Não usar VAD manual com este modelo sem nova verificação.
- **VAD automático:** funcionou com `languageCode=pt-BR`, `Kore`, fixture `preco_botijao` (4,565 s): setup 2,085 s; 1º áudio 201,28 ms; recepção 7,967 s; saída 7,84 s; RTF 1,016; WER 0,182; resposta “O botijão de 13 kg está saindo por cento e vinte reais, mais a taxa de entrega. Qual é o seu endereço?” (mesmo alerta de preço inventado sem ferramenta). Continua `FREE_SANDBOX_ONLY`.

## 5. Modelo recomendado e alternativa local

- **Recomendado para piloto sandbox (melhor S2S gratuito testado):** `gemini-live-1` via `GeminiLiveProvider` (BidiGenerateContent, VAD manual, `languageCode=pt-BR`, voz `Kore`, ferramentas restritas à allowlist `VOICE_AGENT`). Status: **FUNCIONAL MAS NÃO HOMOLOGADO / `FREE_SANDBOX_ONLY`** — usar somente com dados sintéticos até decisão humana explícita; cotas gratuitas (20 RPD, 5 concorrentes) não sustentam produção telefônica.
- **Alternativa local recomendada (produção sem nuvem/custo):** **Piper in-process `pt_BR-faber-medium`** + **Faster-Whisper `base` int8 (CPU)** em cascata turn-based via `VoiceCallSession`. Status: componentes **HOMOLOGADOS em bancada sintética**; pipeline completo para telefonia real **FUNCIONAL MAS NÃO HOMOLOGADO** (latência total 3,5–5,8 s/turno, sem full-duplex, sem gateway SIP/PBX real).
- **Não recomendados:** Fish Realtime1-Mini hospedado (pago, sem chave) / local (sem GPU, licença condicional); Kokoro 82M (RTF 1,61 nesta CPU); `gemini-4-live` como default (VAD manual instável; mesma restrição sandbox); `faster-whisper tiny` (precisão ruim para números) e `small` (RTF 1,33).

## 6. Adaptador implementado (reaproveitando o ecossistema existente)

Arquivos novos/alterados:
- `backend/app/infrastructure/audio/faster_whisper_provider.py` — `FasterWhisperSTTProvider` (lazy load, CPU int8, decodificação via WAV direto/ffmpeg sem PyAV, erros controlados `STT_UNAVAILABLE`/`STT_AUDIO_DECODE_FAILED`/`STT_EMPTY_TRANSCRIPT`).
- `backend/app/infrastructure/audio/piper_local_provider.py` — `PiperLocalTTSProvider` (in-process, carrega voz ONNX uma vez, `SpeechResult` WAV PCM16).
- `backend/app/infrastructure/audio/kokoro_provider.py` — `KokoroTTSProvider` (ONNX local opcional, vozes pt-BR, mapa de idioma `pt-br`).
- `backend/app/infrastructure/audio/gemini_live_provider.py` — `GeminiLiveProvider` (WebSocket BidiGenerateContent; setup com modelo/voz/idioma/instrução/transcrições/ferramentas; VAD manual ou automático; áudio PCM16 16k → 24k; transcrições; `toolCall`/`toolCallCancellation`/`interrupted`/`error`; limite de rodadas de ferramenta; timeout; redação de chave; **guarda fail-closed** que exige `allow_sandbox=True` + chave + modelo).
- `backend/app/infrastructure/audio/gemini_tools.py` — converte `AIToolRegistry` → `functionDeclarations` somente para `VOICE_AGENT.allowed_tools`; instrução de sistema reforçando uso de ferramentas e aprovação humana.
- `backend/app/infrastructure/audio/pcm.py` — WAV/PCM16 e decodificação via ffmpeg (sem enviar áudio para fora).
- `backend/app/infrastructure/audio/factory.py` — resolve `STT_PROVIDER=faster_whisper`, `TTS_PROVIDER=piper_local`/`kokoro`/legados e `get_realtime_voice_provider()` (retorna `None` sem duplo opt-in).
- `backend/app/application/audio/voice_call.py` — `VoiceCallSession(realtime_provider=...)`: caminho S2S usa `decode_audio_to_pcm16` → `run_audio_turn` → WAV base64; callback de ferramenta executa no `AIOrchestrator` via `orch.tool_executor.execute(identity, spec, name, args, conversation_id=...)` (PolicyGate, permissões, aprovação humana, auditoria); `close()` encerra o provider.
- `backend/app/presentation/api/voice_call_ws.py` — endpoint `/audio/voice/call` injeta `get_realtime_voice_provider()` e fecha a sessão no `finally`.
- `backend/app/core/config.py` + `.env.example` — novas flags documentadas (default seguro):
  - `STT_PROVIDER=mock|faster_whisper`, `FASTER_WHISPER_MODEL=base`, `FASTER_WHISPER_COMPUTE_TYPE=int8`, `FASTER_WHISPER_CPU_THREADS=2`, `FASTER_WHISPER_FFMPEG=ffmpeg`
  - `TTS_PROVIDER=mock|piper_local|piper|kokoro`, `PIPER_VOICE=pt_BR-faber-medium`, `PIPER_MODELS_DIR=/models`
  - `KOKORO_MODEL_PATH`, `KOKORO_VOICES_PATH`, `KOKORO_VOICE`, `KOKORO_SPEED`
  - `GEMINI_LIVE_ENABLED=false`, `GEMINI_LIVE_ALLOW_SANDBOX=false`, `GEMINI_LIVE_MODEL=gemini-live-1`, `GEMINI_LIVE_VOICE=Kore`, `GEMINI_LIVE_LANGUAGE_CODE=pt-BR`, `GEMINI_LIVE_MANUAL_ACTIVITY=true`, `GEMINI_LIVE_TIMEOUT_SECONDS=30`
- `backend/scripts/voice_benchmark/benchmark_voice.py` — benchmark reproduzível (`local`, `gemini`, `gemini-tool`, `gemini-interrupt`), com fixtures `fixtures_phrases.json` e gerador `generate_ptbr_fixtures.ps1`.
- Resultados: `backend/scripts/voice_benchmark/results/{local_benchmark,gemini_live_gemini-live-1_paced,gemini_live_gemini-live-1_tool,gemini_live_gemini-live-1_interrupt,gemini_live_gemini-4-live_paced,gemini_live_gemini-4-live_auto_vad}.json` (nenhuma chave nesses arquivos).

Segurança: o modelo nunca altera estoque/preços/pedidos diretamente. As declarações expostas são apenas as 9 ferramentas do `VOICE_AGENT`; a execução passa por `AgentToolExecutor`/PolicyGate/permissões; `create_sales_order` retorna `pending_approval` (aprovação humana). Testes cobrem ferramenta fora da allowlist negada antes do executor, permissão ausente negada e escrita pendente de aprovação.

## 7. Testes executados

- **Pytest (alvo voz/IA): 97 testes passaram** (`9,28 s`):
  - `tests/test_gemini_live_provider.py` — 16 (guarda fail-closed, setup, idiomas, VAD manual/auto, turno com áudio/transcrições, toolCall/toolResponse, allowlist, erro de handler, loop de ferramenta, interrupção, 429/401/500, disconnect/timeout, frame inválido, connect failure sem vazar chave, texto)
  - `tests/test_voice_providers_local.py` — 13 (PCM/WAV, erros, factory, guard realtime, declarações/allowlist/schema, Faster-Whisper, Piper local, Kokoro)
  - `tests/test_voice_realtime_integration.py` — 8 (VoiceCallSession realtime, ferramenta via PolicyGate/AgentToolExecutor, aprovação humana, negação por allowlist/permissão, erro/interrupção/decode, busy guard, TelephonyBridge E2E simulado)
  - `tests/test_voice_call_session.py` — 2; `tests/test_telephony_bridge.py` — 2; `tests/test_ai_providers.py` — 11; `tests/test_ai_provider_catalog.py` — 15; `tests/test_ai_orchestrator_sales.py` — 30
- **Ruff:** `All checks passed!` nos arquivos alterados/novos e script de benchmark.
- **Mypy:** `mypy app` → `Success: no issues found in 438 source files` (inclui pequenos ajustes de tipagem em `bridge.py`, `generic_agent.py` e `orchestrator.py`).
- **Benchmarks reais:** executados via `benchmark_voice.py` com modelos/dependências reais (faster-whisper 1.2.1, piper-tts 1.9.3, kokoro-onnx 0.7.0 em Python 3.14.6; Gemini via WebSocket real com chave do `.env`, sem imprimir segredo).
- **Limitação da suíte completa:** tentativa de `pytest` completo travou por timeout em teste pré-existente de banco (`tests/test_company_context_fail_closed.py`), não relacionado a voz; os testes de voz/IA acima passaram.

## 8. Bloqueios comprovados

1. **Fish Realtime1-Mini hospedado:** API paga (~US$ 1,20/h), sem nível gratuito verificado, sem chave FISH no ambiente → **BLOQUEADO EXTERNAMENTE**.
2. **Fish Realtime1-Mini local:** exige GPU/classe superior; máquina sem NVIDIA/CUDA → **INCOMPATÍVEL**; licença comunitária é condicional (<US$ 500 mil de receita, atribuição, restrição de hospedagem) e pt-BR não verificado oficialmente.
3. **Gemini Live:** nível gratuito é `FREE_SANDBOX_ONLY` (dados podem ser usados para melhorar produtos/revisão humana), com 20 RPD / 5 sessões concorrentes; não pode ser promovido a `FREE_PRODUCTION` sem decisão humana explícita — e a cota gratuita não sustenta produção telefônica. `gemini-live-duplex-1` não funciona no endpoint Bidi (exige Live Interactions API; adaptador não implementado). `gemini-4-live` falhou com VAD manual (timeout) e só funcionou com VAD automático.
4. **Pipeline local:** sem full-duplex/streaming; latência total 3,5–5,8 s por turno nesta CPU; depende de `ffmpeg` e das dependências opcionais/modelos (não instalados por padrão no runtime de produção); faster-whisper `small` é mais lento que tempo real (RTF 1,33); `tiny` tem precisão ruim; Kokoro tem RTF 1,61; Vosk não instala no Python 3.14.
5. **Telefonia real:** não há infraestrutura SIP/PBX/linha disponível; `TelephonyBridge` é protocolo/adaptador testável com áudio WAV base64 e **não faz transcodificação G.711 μ-law/PCM 8 kHz ↔ PCM16 16 kHz** exigida por telefonia real. Nenhum número/serviço foi contratado.
6. **PyAV/Python 3.14:** `faster-whisper` 1.2.1 com PyAV atual quebra ao transcrever por caminho (`TypeError: open() got an unexpected keyword argument 'metadata_errors'`); contornado no provider decodificando via WAV/ffmpeg para array float32. Vosk falhou no build de wheel (`srt`).

## 9. Próximos passos de ativação

1. **Decisão humana de política/privacidade sobre o Gemini gratuito** (uso de dados para treino/revisão humana) e aceite das cotas 20 RPD/5 concorrentes. Sem essa aprovação, manter `GEMINI_LIVE_ENABLED=false` e usar apenas dados sintéticos em sandbox. Não há fallback pago autorizado.
2. **Ativar pipeline local em produção (recomendado para produção sem custo):**
   - Instalar no host/imagem do backend: `ffmpeg`, `faster-whisper` e `piper-tts` (dependências opcionais; hoje imports são lazy e ausentes retornam `STT_UNAVAILABLE`/`TTS_UNAVAILABLE`).
   - Baixar/provisionar modelos em volume persistente: `pt_BR-faber-medium.onnx` + `.json` em `PIPER_MODELS_DIR`; cache do `faster-whisper base` (ou caminho local explícito).
   - Configurar `STT_PROVIDER=faster_whisper`, `TTS_PROVIDER=piper_local`, `FASTER_WHISPER_MODEL=base`, `FASTER_WHISPER_COMPUTE_TYPE=int8`, `PIPER_VOICE=pt_BR-faber-medium`, `PIPER_MODELS_DIR=/models`.
   - Validar em escuta humana pt-BR e, se necessário, reduzir latência (VAD/streaming no STT, cache de respostas, frases curtas; `small` só com CPU mais forte/GPU).
3. **Telefonia real sem contratar fornecedor:** conectar a infraestrutura SIP/PBX/Asterisk existente via `chan_websocket`/gateway; implementar transcodificação de codec telefônico (G.711 μ-law/A-law, 8 kHz ↔ PCM16 16 kHz/24 kHz) e teste de chamada real; manter `TelephonyBridge` como camada de eventos.
4. **Se optar pelo Gemini Live em piloto sandbox:** `GEMINI_LIVE_ENABLED=true`, `GEMINI_LIVE_ALLOW_SANDBOX=true`, `GEMINI_LIVE_MODEL=gemini-live-1`, `GEMINI_LIVE_MANUAL_ACTIVITY=true`, `GEMINI_LIVE_LANGUAGE_CODE=pt-BR`, somente fixtures sintéticas; monitorar erros 429/limites. Para `gemini-4-live`, usar `GEMINI_LIVE_MANUAL_ACTIVITY=false` até revalidar VAD manual. Para `gemini-live-duplex-1`, só com novo adaptador Live Interactions API (não implementado).
5. **Governança:** manter o provider S2S fail-closed; nunca expor chave no frontend/logs; manter ferramentas restritas à allowlist e aprovação humana para escritas; revisar termos de licença antes de qualquer uso comercial de pesos Fish/Kokoro/Piper; registrar evidências de benchmark a cada mudança de modelo/versão.

## 10. Veredito final por bloco

- **Atendimento telefônico pt-BR em tempo real, permanentemente grátis, em produção, nesta máquina:** **não homologado** — nenhum candidato atende a todos os critérios simultaneamente.
- **Melhor S2S em tempo real (sandbox/piloto):** `gemini-live-1` — **FUNCIONAL MAS NÃO HOMOLOGADO / FREE_SANDBOX_ONLY**.
- **Melhor alternativa local (custo zero, dados na máquina):** `PiperLocalTTSProvider (pt_BR-faber-medium)` + `FasterWhisperSTTProvider (base int8)` — componentes **HOMOLOGADOS em bancada sintética**; pipeline telefônico completo **FUNCIONAL MAS NÃO HOMOLOGADO**.
- **Fish Realtime1-Mini:** **BLOQUEADO EXTERNAMENTE** (hospedado pago/sem chave) e **INCOMPATÍVEL** (local sem GPU + licença condicional).
- **Kokoro 82M:** **FUNCIONAL MAS NÃO HOMOLOGADO** (RTF 1,61 nesta CPU).
- **Vosk:** **INCOMPATÍVEL** (build Python 3.14).
- **Gemini Live Duplex 1 / Transcribe Live 1 / Qwen3-TTS:** **APENAS EXPERIMENTAL**.
