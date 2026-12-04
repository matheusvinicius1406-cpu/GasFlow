"""Factory de providers LLM — módulo legado.

A implementação real vive em app/application/ai/provider_factory.py
(toggle ai.enabled + orquestrador multi-provedor). Este módulo permanece
apenas como re-export para não quebrar os importers existentes
(ai.py, whatsapp_gateway.py, contacts/service.py, testes).
"""

from app.application.ai.provider_factory import get_llm_provider  # noqa: F401
