from __future__ import annotations



from app.application.audio.voice_call import VoiceCallSession
from app.domain.audio.provider import SpeechToTextProvider, TextToSpeechProvider, TranscriptionResult, SpeechResult
from app.domain.ai.provider import LLMProvider, LLMResponse


class MockSTT(SpeechToTextProvider):
    @property
    def provider_name(self):
        return "mock-stt"

    def transcribe(self, audio_bytes, mime_type="audio/ogg", language="pt-BR"):
        return TranscriptionResult(text="Quero 2 P13", confidence=0.9, language=language, provider=self.provider_name)

    def health_check(self):
        return True


class MockTTS(TextToSpeechProvider):
    @property
    def provider_name(self):
        return "mock-tts"

    def synthesize(self, text, language="pt-BR"):
        return SpeechResult(audio_bytes=b"audio-bytes", mime_type="audio/ogg", provider=self.provider_name)

    def health_check(self):
        return True


class ScriptedLLM(LLMProvider):
    @property
    def model_name(self):
        return "free-test"

    def health_check(self):
        return True

    def generate(self, messages, temperature=0.3, max_tokens=2048):
        return LLMResponse(content="Posso ajudar com o seu pedido.")

    def generate_structured(self, messages, schema, temperature=0.1, max_tokens=1024):
        return self.generate(messages, temperature=temperature, max_tokens=max_tokens)


def _identity():
    from app.application.ai.tool_runtime import ToolIdentity

    return ToolIdentity(user_id="u1", tenant_id="t1", role="OPERATOR", permissions=frozenset({"ai.use"}))


def test_voice_call_session_processes_turn():
    from app.application.ai.orchestrator import AIOrchestrator
    from app.application.ai.tool_registry import AIToolRegistry
    from app.application.ai.tool_executor import AIToolExecutor
    from app.application.ai.action_service import AIActionApprovalService
    from app.infrastructure.database.connection import SessionLocal

    registry = AIToolRegistry()
    actions = AIActionApprovalService(SessionLocal, registry=registry)
    executor = AIToolExecutor(registry=registry, session_factory=SessionLocal, actions=actions)
    orch = AIOrchestrator(ScriptedLLM(), registry=registry, executor=executor, session_factory=SessionLocal)

    session = VoiceCallSession(
        stt_provider=MockSTT(),
        tts_provider=MockTTS(),
        orchestrator_factory=lambda: orch,
        identity=_identity(),
        tenant_id="t1",
        user_id="u1",
        language="pt-BR",
    )

    import asyncio

    result = asyncio.run(session.process_turn(b"audio", mime_type="audio/ogg"))
    assert result["transcription"] == "Quero 2 P13"
    assert result["reply_text"]
    assert result["audio_base64"] is not None
    assert result["error"] is None
    assert session.state.turn_count == 1


def test_voice_call_session_handles_stt_failure():
    class BadSTT(MockSTT):
        def transcribe(self, audio_bytes, mime_type="audio/ogg", language="pt-BR"):
            return TranscriptionResult(text="", confidence=0.0, error="STT_FAILED", provider=self.provider_name)

    from app.application.ai.orchestrator import AIOrchestrator
    from app.application.ai.tool_registry import AIToolRegistry
    from app.application.ai.tool_executor import AIToolExecutor
    from app.application.ai.action_service import AIActionApprovalService
    from app.infrastructure.database.connection import SessionLocal

    registry = AIToolRegistry()
    actions = AIActionApprovalService(SessionLocal, registry=registry)
    executor = AIToolExecutor(registry=registry, session_factory=SessionLocal, actions=actions)
    orch = AIOrchestrator(ScriptedLLM(), registry=registry, executor=executor, session_factory=SessionLocal)

    session = VoiceCallSession(
        stt_provider=BadSTT(),
        tts_provider=MockTTS(),
        orchestrator_factory=lambda: orch,
        identity=_identity(),
        tenant_id="t1",
        user_id="u1",
    )
    import asyncio

    result = asyncio.run(session.process_turn(b"audio"))
    assert result["error"] == "STT_FAILED"
    assert result["audio_base64"] is None
