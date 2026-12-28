#!/usr/bin/env python3
"""Homologação ponta a ponta do estoque principal em banco TEMPORÁRIO.

Executa o fluxo real via HTTP (TestClient) sobre um SQLite descartável em
diretório temporário — nunca toca o banco do Desktop nem o PostgreSQL de
produção:

1. catálogo principal com os 2 produtos canônicos (água 20 L e P13) e inventário zerado;
2. entrada auditável de 5 un. no Gás P13;
3. pedido público de 2 un. (site) → confirmação/reserva → separação/despacho
   (EN_ROUTE) → entrega (DELIVERED), com baixa única (sem duplicação);
4. devolução pendente de inspeção → aprovação → saldo +1 uma única vez
   (inspeção repetida é idempotente);
5. conferência sem divergência, ajuste e perda na água mineral;
6. financeiro/recebível e relatórios respondendo após a entrega;
7. reabertura do cliente (persistência) mantendo saldos e movimentos.

Saída: JSON com evidências resumidas; código 0 se todas as asserções passarem.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

_ROOT = Path(__file__).resolve()
for parent in _ROOT.parents:
    candidate = parent / "backend"
    if (candidate / "app").is_dir() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))
    if (candidate / "app").is_dir() and candidate.name == "backend":
        break


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    tmpdir = tempfile.mkdtemp(prefix="gasflow-main-stock-flow-")
    db_path = os.path.join(tmpdir, "flow.db")
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ["ENVIRONMENT"] = "test"
    os.environ["ADMIN_PASSWORD"] = "test_password_123"
    os.environ["GASFLOW_INIT_DB_ALEMBIC"] = "0"
    os.environ["GASFLOW_SQLITE_SYNCHRONOUS"] = "OFF"
    os.environ["RATE_LIMIT_MODE"] = "memory"
    os.environ["REALTIME_BACKEND"] = "memory"
    os.environ["APPROVAL_QUEUE_MODE"] = "memory"
    os.environ.pop("FRONTEND_DIST", None)

    from fastapi.testclient import TestClient

    from app.application.settings.settings_service import SettingsService
    from app.core.whatsapp_limits import reset_whatsapp_limit_store
    from app.infrastructure.database.connection import SessionLocal, engine
    from app.infrastructure.database.main_stock_bootstrap import ensure_main_stock
    from app.infrastructure.repositories.payment_model import PaymentMethodRecord
    from app.main import app

    reset_whatsapp_limit_store()
    evidence: dict = {"temporary_database": db_path}

    # 1. Catálogo principal (seed de instalação nova + operação idempotente).
    seed_check = ensure_main_stock(engine, apply=True, source="verify_main_stock_flow")
    evidence["bootstrap_changes_on_fresh_db"] = seed_check["changes_count"]

    def _configure_commerce() -> None:
        db = SessionLocal()
        try:
            svc = SettingsService(db, "default")
            svc.seed_defaults()
            for key, value in {
                "commerce.orders_enabled": True,
                "commerce.delivery_fee": 0.0,
                "commerce.minimum_order": 0.0,
                "commerce.opening_hours": {"start": "00:00", "end": "23:59"},
                "commerce.working_days": [0, 1, 2, 3, 4, 5, 6],
                "commerce.delivery_neighborhoods": ["Centro"],
                "commerce.blocked_product_terms": ["P45"],
                "commerce.cancellation_policy": "",
                "timezone": "America/Sao_Paulo",
            }.items():
                svc.update(key, value, updated_by="verify-main-stock")
            pix = (
                db.query(PaymentMethodRecord)
                .filter(PaymentMethodRecord.tenant_id == "default", PaymentMethodRecord.code == "PIX")
                .first()
            )
            if pix is None:
                db.add(
                    PaymentMethodRecord(
                        id=str(uuid.uuid4()),
                        tenant_id="default",
                        code="PIX",
                        name="PIX",
                        payment_type="PIX",
                        enabled=True,
                        display_order=0,
                    )
                )
            db.commit()
        finally:
            db.close()

    def _inv_map(client: TestClient, headers: dict) -> dict:
        res = client.get("/inventory/", headers=headers)
        assert res.status_code == 200, res.text
        return {item["product_codigo"]: item for item in res.json()["items"]}

    with TestClient(app) as client:
        login = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
        assert login.status_code == 200, login.text
        headers = {"Authorization": f"Bearer {login.json()['token']}"}
        _configure_commerce()

        # 1a. Produtos e inventário zerado vinculados.
        products = client.get("/products/", headers=headers)
        assert products.status_code == 200, products.text
        by_code = {p["codigo"]: p for p in products.json()}
        assert {"000001", "000002"} <= set(by_code), by_code.keys()
        assert "000003" not in by_code, by_code.keys()
        evidence["products"] = [
            {
                "codigo": code,
                "nome": by_code[code]["nome"],
                "tipo": by_code[code]["tipo"],
                "preco": by_code[code]["preco"],
            }
            for code in ("000001", "000002")
        ]
        inv0 = _inv_map(client, headers)
        assert set(inv0) == {"000001", "000002"}, inv0.keys()
        for item in inv0.values():
            assert (item["quantity"], item["quantity_full"], item["quantity_empty"]) == (0, 0, 0)
            assert item["available_quantity"] == 0
        evidence["initial_inventory"] = {
            code: {"quantity": item["quantity"], "available": item["available_quantity"]}
            for code, item in sorted(inv0.items())
        }

        # 1b. Catálogo público: apenas água/P13 visíveis (sem P45) e sem saldo.
        catalog = client.get("/public/catalog/products")
        assert catalog.status_code == 200, catalog.text
        public_codes = [p["codigo"] for p in catalog.json()]
        assert public_codes == ["000001", "000002"], catalog.text
        assert all(p["disponivel"] is False for p in catalog.json())
        evidence["public_catalog_initial"] = [
            {"codigo": p["codigo"], "nome": p["nome"], "preco": p["preco"], "disponivel": p["disponivel"]}
            for p in catalog.json()
        ]

        # 2. Entrada auditável no Gás P13 (000002).
        entry = client.post(
            "/inventory/000002/entries",
            headers=headers,
            json={"quantity": 5, "reason": "Homologação: entrada de teste em banco temporário"},
        )
        assert entry.status_code == 200, entry.text
        entry_body = entry.json()
        assert entry_body["inventory"]["quantity"] == 5
        assert entry_body["inventory"]["quantity_full"] == 5
        assert entry_body["movement"]["type"] == "ENTRY"
        assert entry_body["movement"]["quantity"] == 5
        assert entry_body["movement"]["created_by"], entry_body
        evidence["entry"] = {
            "product_codigo": "000002",
            "quantity": entry_body["movement"]["quantity"],
            "movement_id": entry_body["movement"]["id"],
            "balance_before": entry_body["movement"]["balance_before"],
            "balance_after": entry_body["movement"]["balance_after"],
            "created_by": entry_body["movement"]["created_by"],
        }

        catalog_after_entry = client.get("/public/catalog/products").json()
        p13_public = next(p for p in catalog_after_entry if p["codigo"] == "000002")
        assert p13_public["disponivel"] is True
        assert p13_public["preco"] == 120.0

        # 3. Pedido público de 2 un. do P13.
        phone = "119" + f"{uuid.uuid4().int % 100_000_000:08d}"
        order_res = client.post(
            "/public/orders",
            headers={"Idempotency-Key": f"verify-flow-{uuid.uuid4()}"},
            json={
                "customer": {
                    "nome": "Cliente Homologação",
                    "telefone": phone,
                    "rua": "Rua do Teste",
                    "numero": "100",
                    "bairro": "Centro",
                },
                "items": [{"product_codigo": "000002", "quantity": 2}],
                "payment_method": "PIX",
                "notes": "Pedido de homologação",
                "lgpdConsent": True,
            },
        )
        assert order_res.status_code == 201, order_res.text
        order = order_res.json()
        order_code = order["order_codigo"]
        assert order["status"] == "PENDING"
        assert order["subtotal"] == 240.0
        evidence["order_created"] = {
            "order_codigo": order_code,
            "status": order["status"],
            "subtotal": order["subtotal"],
            "payment_method": order["payment_method"],
        }

        # Confirmação: reserva sem debitar.
        confirm = client.patch(
            f"/orders/{order_code}/status", headers=headers, json={"status": "CONFIRMED"}
        )
        assert confirm.status_code == 200, confirm.text
        assert confirm.json()["status"] == "CONFIRMED"
        inv_reserved = _inv_map(client, headers)["000002"]
        assert inv_reserved["quantity"] == 5
        assert inv_reserved["reserved_quantity"] == 2
        assert inv_reserved["available_quantity"] == 3
        evidence["after_confirmation"] = {
            "quantity": inv_reserved["quantity"],
            "reserved": inv_reserved["reserved_quantity"],
            "available": inv_reserved["available_quantity"],
        }

        # Entrega (separação/despacho → trânsito → entrega).
        delivery_res = client.post(
            f"/delivery/orders/{order_code}/delivery",
            headers=headers,
            json={"priority": "NORMAL", "notes": "Entrega de homologação"},
        )
        assert delivery_res.status_code == 200, delivery_res.text
        delivery = delivery_res.json()["delivery"]
        delivery_id = delivery["id"]
        assert delivery["status"] == "PENDING"

        driver_res = client.post(
            "/delivery/drivers",
            headers=headers,
            json={"name": "Entregador Homologação", "phone": "11988887777"},
        )
        assert driver_res.status_code == 201, driver_res.text
        driver_id = driver_res.json()["driver_id"]

        assign = client.patch(
            f"/delivery/deliveries/{delivery_id}/assign",
            headers=headers,
            json={"driver_id": driver_id, "expected_version": delivery["version"]},
        )
        assert assign.status_code == 200, assign.text

        en_route = client.patch(
            f"/delivery/deliveries/{delivery_id}/status",
            headers=headers,
            json={"status": "EN_ROUTE"},
        )
        assert en_route.status_code == 200, en_route.text
        inv_transit = _inv_map(client, headers)["000002"]
        assert inv_transit["quantity"] == 3
        assert inv_transit["quantity_full"] == 3
        assert inv_transit["reserved_quantity"] == 0
        assert inv_transit["in_transit_quantity"] == 2
        evidence["after_dispatch_en_route"] = {
            "quantity": inv_transit["quantity"],
            "reserved": inv_transit["reserved_quantity"],
            "in_transit": inv_transit["in_transit_quantity"],
        }

        arrived = client.patch(
            f"/delivery/deliveries/{delivery_id}/status",
            headers=headers,
            json={"status": "ARRIVED"},
        )
        assert arrived.status_code == 200, arrived.text
        delivered = client.patch(
            f"/delivery/deliveries/{delivery_id}/status",
            headers=headers,
            json={"status": "DELIVERED", "proof_type": "PHOTO"},
        )
        assert delivered.status_code == 200, delivered.text
        inv_delivered = _inv_map(client, headers)["000002"]
        assert inv_delivered["quantity"] == 3
        assert inv_delivered["quantity_full"] == 3
        assert inv_delivered["quantity_empty"] == 2
        assert inv_delivered["reserved_quantity"] == 0
        assert inv_delivered["in_transit_quantity"] == 0
        order_after = client.get(f"/orders/{order_code}", headers=headers)
        assert order_after.status_code == 200, order_after.text
        assert order_after.json()["status"] == "DELIVERED"
        movement_list = client.get("/inventory/000002/movements?page_size=100", headers=headers)
        assert movement_list.status_code == 200, movement_list.text
        delivery_movs = [
            m
            for m in movement_list.json()["items"]
            if m["reference_type"] == "DELIVERY"
            and str(m.get("reference_id") or "").startswith(delivery_id)
        ]
        sale_movs = [m for m in delivery_movs if m["type"] == "SALE"]
        dispatch_movs = [m for m in delivery_movs if m["type"] == "DISPATCH"]
        assert len(sale_movs) == 1, sale_movs
        assert len(dispatch_movs) == 1, dispatch_movs
        # Repetir DELIVERED não pode duplicar baixa/movimento.
        repeat_delivered = client.patch(
            f"/delivery/deliveries/{delivery_id}/status",
            headers=headers,
            json={"status": "DELIVERED"},
        )
        assert repeat_delivered.status_code == 200, repeat_delivered.text
        inv_after_repeat = _inv_map(client, headers)["000002"]
        assert inv_after_repeat["quantity"] == 3
        movement_list2 = client.get("/inventory/000002/movements?page_size=100", headers=headers).json()
        sale_movs2 = [
            m
            for m in movement_list2["items"]
            if m["reference_type"] == "DELIVERY"
            and str(m.get("reference_id") or "").startswith(delivery_id)
            and m["type"] == "SALE"
        ]
        assert len(sale_movs2) == 1, sale_movs2
        evidence["after_delivery"] = {
            "order_status": order_after.json()["status"],
            "quantity": inv_delivered["quantity"],
            "quantity_full": inv_delivered["quantity_full"],
            "quantity_empty": inv_delivered["quantity_empty"],
            "in_transit": inv_delivered["in_transit_quantity"],
            "dispatch_movements": len(dispatch_movs),
            "sale_movements": len(sale_movs),
            "sale_movements_after_repeat": len(sale_movs2),
        }

        # 4. Devolução: pendente de inspeção → aprovação única.
        ret_res = client.post(
            "/inventory/returns",
            headers=headers,
            json={
                "product_codigo": "000002",
                "quantity": 1,
                "order_codigo": order_code,
                "reason": "Homologação: devolução de 1 botijão",
            },
        )
        assert ret_res.status_code == 201, ret_res.text
        ret = ret_res.json()
        assert ret["status"] == "PENDING_INSPECTION"
        inv_pending = _inv_map(client, headers)["000002"]
        assert inv_pending["quantity"] == 3
        assert inv_pending["pending_inspection_quantity"] == 1
        assert inv_pending["available_quantity"] == 3

        inspect = client.post(
            f"/inventory/returns/{ret['id']}/inspect",
            headers=headers,
            json={"decision": "APPROVED", "reason": "Homologação: produto íntegro"},
        )
        assert inspect.status_code == 200, inspect.text
        assert inspect.json()["status"] == "APPROVED"
        inv_approved = _inv_map(client, headers)["000002"]
        assert inv_approved["quantity"] == 4
        assert inv_approved["quantity_full"] == 4
        assert inv_approved["pending_inspection_quantity"] == 0
        inspect_again = client.post(
            f"/inventory/returns/{ret['id']}/inspect",
            headers=headers,
            json={"decision": "APPROVED", "reason": "Homologação: repetição idempotente"},
        )
        assert inspect_again.status_code == 200, inspect_again.text
        inv_approved2 = _inv_map(client, headers)["000002"]
        assert inv_approved2["quantity"] == 4
        movement_list3 = client.get("/inventory/000002/movements?page_size=100", headers=headers).json()
        return_movs = [
            m
            for m in movement_list3["items"]
            if m["reference_type"] == "STOCK_RETURN" and m["reference_id"] == str(ret["id"])
        ]
        assert sorted(m["type"] for m in return_movs) == ["RETURN_APPROVED", "RETURN_PENDING"], return_movs
        evidence["return"] = {
            "return_id": ret["id"],
            "status": inspect.json()["status"],
            "quantity_after_approval": inv_approved["quantity"],
            "quantity_after_repeat_inspect": inv_approved2["quantity"],
            "movements": sorted(m["type"] for m in return_movs),
        }

        # 5. Conferência sem divergência + ajuste + perda na água (000001).
        conf_res = client.post(
            "/inventory/conferences",
            headers=headers,
            json={
                "kind": "CLOSING",
                "notes": "Conferência de homologação",
                "items": [{"product_codigo": "000002", "physical_quantity": 4}],
            },
        )
        assert conf_res.status_code == 201, conf_res.text
        conf = conf_res.json()
        conf_confirm = client.post(
            f"/inventory/conferences/{conf['id']}/confirm",
            headers=headers,
            json={"item_reasons": {}},
        )
        assert conf_confirm.status_code == 200, conf_confirm.text
        assert conf_confirm.json()["status"] == "CONFIRMED"
        assert _inv_map(client, headers)["000002"]["quantity"] == 4

        adjust = client.post(
            "/inventory/000001/adjustments",
            headers=headers,
            json={"new_quantity": 2, "reason": "Homologação: ajuste de contagem"},
        )
        assert adjust.status_code == 200, adjust.text
        assert adjust.json()["inventory"]["quantity"] == 2
        assert adjust.json()["movement"]["type"] == "ADJUSTMENT"
        loss = client.post(
            "/inventory/000001/losses",
            headers=headers,
            json={"quantity": 1, "reason": "Homologação: perda simulada"},
        )
        assert loss.status_code == 200, loss.text
        assert loss.json()["inventory"]["quantity"] == 1
        assert loss.json()["movement"]["type"] == "SALE"
        assert loss.json()["movement"]["reference_type"] == "LOSS"
        evidence["conference_and_adjustments"] = {
            "conference_id": conf["id"],
            "conference_status": conf_confirm.json()["status"],
            "water_after_adjust_and_loss": _inv_map(client, headers)["000001"]["quantity"],
        }

        # 6. Financeiro e relatórios refletem a venda entregue.
        receivables = client.get("/finance/receivables", headers=headers)
        assert receivables.status_code == 200, receivables.text
        receivable_items = receivables.json().get("items") or receivables.json().get("receivables") or []
        assert any((r.get("order_codigo") == order_code) for r in receivable_items), receivables.text
        daily = client.get("/reports/daily", headers=headers)
        assert daily.status_code == 200, daily.text
        summary = client.get("/reports/summary", headers=headers)
        assert summary.status_code == 200, summary.text
        evidence["finance_and_reports"] = {
            "receivable_for_order": True,
            "finance_daily_status": daily.status_code,
            "reports_summary_status": summary.status_code,
        }

        # 7. Reabertura do cliente (persistência): saldos e movimentos mantidos.
        inv_before_close = _inv_map(client, headers)
        movements_before_close = client.get(
            "/inventory/000002/movements?page_size=100", headers=headers
        ).json()["total"]

    with TestClient(app) as client2:
        login2 = client2.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
        assert login2.status_code == 200, login2.text
        headers2 = {"Authorization": f"Bearer {login2.json()['token']}"}
        inv_after_reopen = _inv_map(client2, headers2)
        assert inv_after_reopen["000002"]["quantity"] == inv_before_close["000002"]["quantity"] == 4
        assert inv_after_reopen["000001"]["quantity"] == inv_before_close["000001"]["quantity"] == 1
        movements_after_reopen = client2.get(
            "/inventory/000002/movements?page_size=100", headers=headers2
        ).json()["total"]
        assert movements_after_reopen == movements_before_close
        evidence["after_reopen"] = {
            "inventory": {
                code: {
                    "quantity": item["quantity"],
                    "full": item["quantity_full"],
                    "empty": item["quantity_empty"],
                }
                for code, item in sorted(inv_after_reopen.items())
            },
            "p13_movements_total": movements_after_reopen,
        }

    evidence["ok"] = True
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
