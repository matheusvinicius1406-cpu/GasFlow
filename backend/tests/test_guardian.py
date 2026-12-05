"""Testes do Guardian (Missão C) — política e serviço, sem infraestrutura.

Coletores são injetados: nenhum teste lê ``/proc``, abre banco ou faz HTTP.
Cobre o contrato central: severidade determinística, alívio apenas do NÃO
essencial, proibição de ações destrutivas, cooldown de incidentes e
recuperação após um CRITICAL.
"""

from __future__ import annotations

import pytest

from app.application.guardian.policy import (
    CRITICAL_PATHS,
    FORBIDDEN_ACTIONS,
    Severity,
    evaluate,
)
from app.application.guardian.service import GuardianService


def _snapshot(resources=None, probes=None, queues=None):
    return {
        "resources": resources or {},
        "probes": probes or {},
        "queues": queues or {},
    }


# ── Política ────────────────────────────────────────────


def test_snapshot_limpo_fica_ok():
    diagnosis = evaluate(
        _snapshot(
            resources={"cpu_percent": 10.0, "memory_percent": 20.0, "disk_percent": 30.0},
            probes={"database": {"ok": True, "latency_ms": 5.0}},
        )
    )
    assert diagnosis.severity is Severity.OK
    assert diagnosis.actions == []
    assert diagnosis.shedding is False
    assert diagnosis.findings == []


def test_cpu_alta_vira_warn_com_alert():
    diagnosis = evaluate(_snapshot(resources={"cpu_percent": 85.0}))
    assert diagnosis.severity is Severity.WARN
    assert diagnosis.shedding is False
    assert diagnosis.actions == ["log_incident", "alert"]
    assert diagnosis.findings[0].metric == "cpu_percent"


@pytest.mark.parametrize(
    ("metric", "value"),
    [
        ("cpu_percent", 96.0),
        ("memory_percent", 96.0),
        ("swap_percent", 90.0),
        ("disk_percent", 95.0),
        ("load_per_core", 3.0),
    ],
)
def test_recurso_critical_alivia_apenas_nao_essencial(metric, value):
    diagnosis = evaluate(_snapshot(resources={metric: value}))
    assert diagnosis.severity is Severity.CRITICAL
    assert diagnosis.shedding is True
    assert "shed_non_critical" in diagnosis.actions
    assert "signal_backpressure" in diagnosis.actions
    assert "protect_critical_paths" in diagnosis.actions


def test_banco_fora_e_critical_e_protege_o_essencial():
    diagnosis = evaluate(_snapshot(probes={"database": {"ok": False, "error": "down"}}))
    assert diagnosis.severity is Severity.CRITICAL
    assert diagnosis.protected == list(CRITICAL_PATHS)
    assert "orders" in diagnosis.protected
    assert diagnosis.shedding is True


def test_whatsapp_fora_e_apenas_warn():
    diagnosis = evaluate(_snapshot(probes={"whatsapp": {"ok": False, "error": "HTTP 502"}}))
    assert diagnosis.severity is Severity.WARN
    assert diagnosis.shedding is False


def test_sonda_redis_ignorada_quando_skip():
    diagnosis = evaluate(_snapshot(probes={"redis": {"ok": True, "skipped": True}}))
    assert diagnosis.severity is Severity.OK


def test_fila_grande_alerta_e_nao_e_essencial():
    warn = evaluate(_snapshot(queues={"automation": 25}))
    assert warn.severity is Severity.WARN
    assert warn.findings[0].essential is False

    crit = evaluate(_snapshot(queues={"automation": 150}))
    assert crit.severity is Severity.CRITICAL
    assert crit.findings[0].metric == "queue.automation"


def test_decisao_nunca_contem_acao_proibida():
    diagnosis = evaluate(
        _snapshot(
            resources={"cpu_percent": 99.0},
            probes={"database": {"ok": False}},
        )
    )
    assert not (set(diagnosis.actions) & set(FORBIDDEN_ACTIONS))


# ── Serviço ────────────────────────────────────────────


def test_servico_registra_incidente_uma_vez_no_cooldown():
    clock = {"now": 1000.0}
    state = {"resources": {"cpu_percent": 90.0}}
    service = GuardianService(
        resource_collector=lambda: state["resources"],
        probe_collector=lambda: {},
        cooldown_seconds=300.0,
        clock=lambda: clock["now"],
    )

    first = service.run_cycle()
    assert first["severity"] == "warn"
    assert len(first["incidents"]) == 1

    clock["now"] += 10
    second = service.run_cycle()
    assert len(second["incidents"]) == 1  # cooldown segura o repetido

    clock["now"] += 400
    third = service.run_cycle()
    assert len(third["incidents"]) == 2


def test_servico_escala_para_critical_e_registra_recuperacao():
    clock = {"now": 500.0}
    state = {"resources": {"cpu_percent": 50.0}}
    service = GuardianService(
        resource_collector=lambda: state["resources"],
        probe_collector=lambda: {},
        cooldown_seconds=0.0,
        clock=lambda: clock["now"],
    )

    assert service.run_cycle()["severity"] == "ok"

    state["resources"] = {"cpu_percent": 99.0}
    clock["now"] += 1
    critical = service.run_cycle()
    assert critical["severity"] == "critical"
    assert critical["shedding"] is True
    assert service.shedding is True

    state["resources"] = {"cpu_percent": 10.0}
    clock["now"] += 1
    recovered = service.run_cycle()
    assert recovered["severity"] == "ok"
    assert recovered["shedding"] is False
    assert service.shedding is False
    kinds = [incident["kind"] for incident in recovered["incidents"]]
    assert kinds == ["recovered", "finding"]


def test_servico_nao_quebra_quando_coletor_falha():
    def boom():
        raise RuntimeError("sem /proc")

    service = GuardianService(
        resource_collector=boom,
        probe_collector=boom,
        clock=lambda: 1.0,
    )
    status = service.run_cycle()
    assert status["severity"] == "ok"
    assert status["resources"] == {}
    assert status["probes"] == {}


def test_status_antes_do_primeiro_ciclo():
    service = GuardianService(
        resource_collector=lambda: {},
        probe_collector=lambda: {},
        clock=lambda: 1.0,
    )
    assert service.has_run is False
    status = service.status()
    assert status["cycles"] == 0
    assert status["last_cycle_at"] is None
    assert status["policy"]["forbidden_actions"] == list(FORBIDDEN_ACTIONS)
