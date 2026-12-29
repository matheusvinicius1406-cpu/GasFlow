"""Camada de orquestração de agentes do GasFlow AI.

Construída SOBRE o AIEngine/AIToolExecutor existentes: não cria outro motor de
IA, não acessa o banco diretamente e não executa código gerado pelo modelo.
"""

from app.application.ai.orchestrator.agents import (  # noqa: F401
    SALES_AGENT,
    AgentRegistry,
    AgentRegistryError,
    AgentSpec,
    default_agent_registry,
)
from app.application.ai.orchestrator.orchestrator import (  # noqa: F401
    AIOrchestrator,
    OrchestratorResult,
)
