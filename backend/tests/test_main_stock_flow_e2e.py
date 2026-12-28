"""E2E do estoque principal em banco SQLite TEMPORÁRIO (subprocesso isolado).

Executa `scripts/maintenance/verify_main_stock_flow.py`, que sobe o app com
`DATABASE_URL` apontando para um arquivo descartável em diretório temporário.
Nunca toca o banco do Desktop nem o PostgreSQL de produção.

Fluxo comprovado: produtos canônicos vinculados → entrada auditável →
pedido público → reserva → despacho/trânsito → entrega com baixa única →
devolução pendente de inspeção → aprovação idempotente → conferência →
ajuste/perda → financeiro/relatórios → reabertura do cliente mantendo saldos.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def test_main_stock_flow_end_to_end_in_temporary_database() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    script = repo_root / "scripts" / "maintenance" / "verify_main_stock_flow.py"
    assert script.is_file(), script

    env = os.environ.copy()
    env.pop("DATABASE_URL", None)
    env.pop("GASFLOW_DESKTOP_DB", None)

    proc = subprocess.run(
        [sys.executable, str(script)],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    assert proc.returncode == 0, proc.stdout[-4000:] + "\n" + proc.stderr[-4000:]

    lines = proc.stdout.splitlines()
    start = next(i for i, line in enumerate(lines) if '"temporary_database"' in line) - 1
    evidence = json.loads("\n".join(lines[start:]))

    assert evidence["ok"] is True
    assert evidence["products"] == [
        {"codigo": "000001", "nome": "Água mineral — 20 litros", "tipo": "AGUA", "preco": 10.0},
        {"codigo": "000002", "nome": "Gás P13 — 13 kg", "tipo": "GAS", "preco": 120.0},
        {"codigo": "000003", "nome": "Gás P45 — 45 kg", "tipo": "GAS", "preco": 0.0},
    ]
    assert all(v["quantity"] == 0 for v in evidence["initial_inventory"].values())
    assert [p["codigo"] for p in evidence["public_catalog_initial"]] == ["000001", "000002"]
    assert evidence["entry"]["balance_before"] == 0
    assert evidence["entry"]["balance_after"] == 5
    assert evidence["after_confirmation"] == {"quantity": 5, "reserved": 2, "available": 3}
    assert evidence["after_dispatch_en_route"] == {"quantity": 3, "reserved": 0, "in_transit": 2}
    assert evidence["after_delivery"]["dispatch_movements"] == 1
    assert evidence["after_delivery"]["sale_movements"] == 1
    assert evidence["after_delivery"]["sale_movements_after_repeat"] == 1
    assert evidence["return"]["status"] == "APPROVED"
    assert evidence["return"]["quantity_after_approval"] == 4
    assert evidence["return"]["quantity_after_repeat_inspect"] == 4
    assert evidence["conference_and_adjustments"]["conference_status"] == "CONFIRMED"
    assert evidence["conference_and_adjustments"]["water_after_adjust_and_loss"] == 1
    assert evidence["finance_and_reports"]["receivable_for_order"] is True
    assert evidence["after_reopen"]["inventory"]["000002"] == {"quantity": 4, "full": 4, "empty": 2}
    assert evidence["after_reopen"]["inventory"]["000001"] == {"quantity": 1, "full": 1, "empty": 0}
