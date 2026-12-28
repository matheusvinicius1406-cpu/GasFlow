"""Reconciliação idempotente e reversível do estoque principal (tenant `default`).

Objetivo:
- garantir os 3 produtos canônicos do catálogo principal — Água mineral 20 L,
  Gás P13 13 kg e Gás P45 45 kg — reutilizando produtos legados existentes
  (códigos 000001/000002 no Desktop) e criando apenas os ausentes;
- vincular cada produto à tabela única `inventory` do tenant `default` com
  saldo ZERO (nenhuma quantidade física é presumida);
- registrar cada alteração em `auth_audit_log` e gerar um journal JSON que
  permite rollback exato enquanto os registros criados não tiverem sido usados.

Decisões de dados (não inventar valores comerciais):
- preços 10,00 (água 20 L) e 120,00 (P13; cartão 125,00/130,00) vêm do seed
  legado `catalog_seed_v1`, documentado no código como informados pelo dono;
- P45 não tem preço oficial em nenhum banco: nasce com `preco=0.0`
  (placeholder "não configurado"), bloqueado para novas vendas pelo termo
  `commerce.blocked_product_terms` e protegido pela validação de preço > 0;
- produtos existentes preservam preço, cartão e demais campos; apenas o nome
  é alinhado ao nome canônico quando necessário.

A operação é idempotente: reexecutar não altera nem duplica nada. O rollback
recusa remover produtos/inventários que já tenham movimentações, reservas,
pedidos ou saldo diferente de zero.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import uuid4

from sqlalchemy import inspect as sa_inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.infrastructure.repositories.auth_model import AuthAuditModel
from app.infrastructure.repositories.inventory_model import (
    InventoryModel,
    StockConferenceItemModel,
    StockMovementModel,
    StockReservationModel,
    StockReturnModel,
)
from app.infrastructure.repositories.order_item_model import OrderItemModel
from app.infrastructure.repositories.product_model import ProductModel

DEFAULT_TENANT_ID = "default"
ACTOR_ID = "system:main-stock-bootstrap"
RESOURCE = "main_stock"
ACTION_APPLY = "main_stock.bootstrap"
ACTION_ROLLBACK = "main_stock.rollback"

# Nomes canônicos exigidos pela missão (travessão U+2014).
CANONICAL_PRODUCTS: List[Dict[str, Any]] = [
    {
        "key": "agua_20l",
        "nome": "Água mineral — 20 litros",
        "tipo": "AGUA",
        "preco": 10.0,
        "cartao_habilitado": False,
        "preco_cartao_1x": None,
        "preco_cartao_2x": None,
        "preco_origem": "legacy_seed_catalog_seed_v1",
    },
    {
        "key": "gas_p13",
        "nome": "Gás P13 — 13 kg",
        "tipo": "GAS",
        "preco": 120.0,
        "cartao_habilitado": True,
        "preco_cartao_1x": 125.0,
        "preco_cartao_2x": 130.0,
        "preco_origem": "legacy_seed_catalog_seed_v1",
    },
    {
        "key": "gas_p45",
        "nome": "Gás P45 — 45 kg",
        "tipo": "GAS",
        "preco": 0.0,
        "cartao_habilitado": False,
        "preco_cartao_1x": None,
        "preco_cartao_2x": None,
        "preco_origem": "not_configured_placeholder_zero",
    },
]


def _norm_text(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.upper().strip()


def _tokens(value: Any) -> set[str]:
    return {tok for tok in re.split(r"[^A-Z0-9]+", _norm_text(value)) if tok}


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt is not None else None


def _product_snapshot(model: ProductModel) -> Dict[str, Any]:
    return {
        "id": model.id,
        "codigo": model.codigo,
        "nome": model.nome,
        "tipo": model.tipo,
        "preco": model.preco,
        "estoque": model.estoque,
        "ativo": bool(model.ativo) if model.ativo is not None else None,
        "cartao_habilitado": (
            bool(model.cartao_habilitado) if model.cartao_habilitado is not None else None
        ),
        "preco_cartao_1x": model.preco_cartao_1x,
        "preco_cartao_2x": model.preco_cartao_2x,
        "descricao": model.descricao,
        "unidade": model.unidade,
        "imagem_url": model.imagem_url,
        "updated_at": _iso(model.updated_at),
    }


def _inventory_snapshot(model: InventoryModel) -> Dict[str, Any]:
    return {
        "id": model.id,
        "product_codigo": model.product_codigo,
        "quantity": model.quantity,
        "minimum_quantity": model.minimum_quantity,
        "maximum_quantity": model.maximum_quantity,
        "quantity_full": model.quantity_full,
        "quantity_empty": model.quantity_empty,
        "reserved_quantity": model.reserved_quantity,
        "in_transit_quantity": model.in_transit_quantity,
        "pending_inspection_quantity": model.pending_inspection_quantity,
        "updated_at": _iso(model.updated_at),
    }


def _matches_spec(spec_key: str, product: ProductModel) -> bool:
    tokens = _tokens(product.nome)
    tipo = _norm_text(product.tipo)
    if spec_key == "agua_20l":
        if "P13" in tokens or "P45" in tokens:
            return False
        return tipo in ("AGUA", "WATER") or "AGUA" in tokens or "WATER" in tokens
    if spec_key == "gas_p13":
        if "P45" in tokens:
            return False
        return "P13" in tokens
    if spec_key == "gas_p45":
        return "P45" in tokens or ("45" in tokens and "KG" in tokens)
    return False


def _find_existing(
    products: List[ProductModel], spec: Dict[str, Any]
) -> List[ProductModel]:
    return [p for p in products if _matches_spec(spec["key"], p)]


def _allocate_code(used_codes: set[str]) -> str:
    numeric = [int(c) for c in used_codes if str(c or "").strip().isdigit()]
    candidate = max(numeric, default=0) + 1
    while f"{candidate:06d}" in used_codes:
        candidate += 1
    used_codes.add(f"{candidate:06d}")
    return f"{candidate:06d}"


def _next_audit_row(
    *,
    tenant_id: str,
    action: str,
    batch_id: str,
    source: str,
    backend: str,
    details: Dict[str, Any],
    before: Any,
    after: Any,
) -> AuthAuditModel:
    return AuthAuditModel(
        id=str(uuid4()),
        actor_id=ACTOR_ID,
        actor_type="SYSTEM",
        tenant_id=tenant_id,
        action=action,
        resource=RESOURCE,
        resource_id=batch_id,
        result="SUCCESS",
        timestamp=datetime.utcnow(),
        ip_address="",
        user_agent=f"reconcile_main_stock:{source}",
        correlation_id=batch_id,
        details=details,
        before_json=before,
        after_json=after,
        platform="desktop" if backend == "sqlite" else "web",
    )


def _require_tables(engine: Engine) -> None:
    inspector = sa_inspect(engine)
    for table in ("products", "inventory", "auth_audit_log"):
        if not inspector.has_table(table):
            raise RuntimeError(f"Tabela obrigatória ausente: {table}")


def _resolve_canonical_products(
    products: List[ProductModel], tenant_id: str
) -> Dict[str, Dict[str, Any]]:
    resolved: Dict[str, Dict[str, Any]] = {}
    matched_ids: set[int] = set()
    for spec in CANONICAL_PRODUCTS:
        matches = _find_existing(products, spec)
        if len(matches) > 1:
            codes = ", ".join(str(m.codigo) for m in matches)
            raise ValueError(
                f"Mais de um produto candidato para {spec['nome']} no tenant "
                f"'{tenant_id}' (códigos: {codes}); resolva manualmente antes."
            )
        match = matches[0] if matches else None
        if match is not None and match.id in matched_ids:
            raise ValueError(
                f"Produto {match.codigo} casou com mais de um item canônico; "
                "resolva manualmente antes."
            )
        resolved[spec["key"]] = {"spec": spec, "existing": match}
        if match is not None:
            matched_ids.add(match.id)
    return resolved


def _ensure_product_for_spec(
    db: Session,
    *,
    tenant_id: str,
    spec: Dict[str, Any],
    existing: Optional[ProductModel],
    used_codes: set[str],
    apply: bool,
    now: datetime,
    changes: List[Dict[str, Any]],
) -> tuple[ProductModel, str, str]:
    if existing is not None:
        action = "reused"
        if existing.nome != spec["nome"]:
            before = {
                "nome": existing.nome,
                "updated_at": _iso(existing.updated_at),
            }
            if apply:
                existing.nome = spec["nome"]
                existing.updated_at = now
                db.flush()
            changes.append(
                {
                    "type": "rename_product",
                    "key": spec["key"],
                    "product_id": existing.id,
                    "codigo": existing.codigo,
                    "before": before,
                    "after": {"nome": spec["nome"]},
                }
            )
            action = "renamed"
        return existing, action, "preserved_existing"

    codigo = _allocate_code(used_codes)
    new_product = ProductModel(
        tenant_id=tenant_id,
        codigo=codigo,
        nome=spec["nome"],
        tipo=spec["tipo"],
        preco=float(spec["preco"]),
        estoque=0,
        ativo=True,
        cartao_habilitado=bool(spec["cartao_habilitado"]),
        preco_cartao_1x=spec["preco_cartao_1x"],
        preco_cartao_2x=spec["preco_cartao_2x"],
        descricao=None,
        unidade=None,
        imagem_url=None,
        created_at=now,
        updated_at=now,
    )
    if apply:
        db.add(new_product)
        db.flush()
    else:
        # No dry-run ainda não há id real; usa None apenas no preview.
        new_product.id = None
    changes.append(
        {
            "type": "create_product",
            "key": spec["key"],
            "product_id": new_product.id,
            "codigo": codigo,
            "before": None,
            "after": {
                "codigo": codigo,
                "nome": spec["nome"],
                "tipo": spec["tipo"],
                "preco": float(spec["preco"]),
                "cartao_habilitado": bool(spec["cartao_habilitado"]),
                "preco_cartao_1x": spec["preco_cartao_1x"],
                "preco_cartao_2x": spec["preco_cartao_2x"],
                "ativo": True,
                "estoque_legado": 0,
            },
        }
    )
    return new_product, "created", str(spec["preco_origem"])


def _ensure_inventory_for_spec(
    db: Session,
    *,
    tenant_id: str,
    spec_key: str,
    codigo: str,
    apply: bool,
    now: datetime,
    changes: List[Dict[str, Any]],
) -> tuple[str, Optional[Dict[str, Any]]]:
    inv = (
        db.query(InventoryModel)
        .filter(
            InventoryModel.tenant_id == tenant_id,
            InventoryModel.product_codigo == codigo,
        )
        .first()
    )
    if inv is not None:
        return "existing", _inventory_snapshot(inv)

    new_inv = InventoryModel(
        tenant_id=tenant_id,
        product_codigo=codigo,
        quantity=0,
        minimum_quantity=0,
        maximum_quantity=None,
        quantity_full=0,
        quantity_empty=0,
        reserved_quantity=0,
        in_transit_quantity=0,
        pending_inspection_quantity=0,
        updated_at=now,
    )
    if apply:
        db.add(new_inv)
        db.flush()
    else:
        new_inv.id = None
    changes.append(
        {
            "type": "create_inventory",
            "key": spec_key,
            "inventory_id": new_inv.id,
            "product_codigo": codigo,
            "before": None,
            "after": _inventory_snapshot(new_inv),
        }
    )
    return "created", None


def ensure_main_stock(
    engine: Engine,
    *,
    tenant_id: str = DEFAULT_TENANT_ID,
    apply: bool = False,
    source: str = "cli",
) -> Dict[str, Any]:
    """Garante os 3 produtos canônicos + inventário zerado no tenant.

    Retorna um dicionário com o plano/resultado. Com ``apply=False`` (padrão)
    faz apenas dry-run, sem commit nem auditoria.
    """
    backend = engine.url.get_backend_name()
    database = engine.url.database
    batch_id = str(uuid4())
    now = datetime.utcnow()
    changes: List[Dict[str, Any]] = []
    summary_products: List[Dict[str, Any]] = []
    before_products: List[Dict[str, Any]] = []
    before_inventory: List[Dict[str, Any]] = []

    with Session(engine) as db:
        # Garante que o schema mínimo existe antes de qualquer leitura.
        _require_tables(engine)
        products = (
            db.query(ProductModel)
            .filter(ProductModel.tenant_id == tenant_id)
            .order_by(ProductModel.id.asc())
            .all()
        )
        used_codes = {str(p.codigo) for p in products if p.codigo}
        resolved = _resolve_canonical_products(products, tenant_id)

        for spec in CANONICAL_PRODUCTS:
            entry = resolved[spec["key"]]
            existing: Optional[ProductModel] = entry["existing"]
            if existing is not None:
                before_products.append(_product_snapshot(existing))

            product_model, action, preco_origem = _ensure_product_for_spec(
                db,
                tenant_id=tenant_id,
                spec=spec,
                existing=existing,
                used_codes=used_codes,
                apply=apply,
                now=now,
                changes=changes,
            )
            codigo_final = str(product_model.codigo)
            inventory_action, inv_before = _ensure_inventory_for_spec(
                db,
                tenant_id=tenant_id,
                spec_key=spec["key"],
                codigo=codigo_final,
                apply=apply,
                now=now,
                changes=changes,
            )
            if inv_before is not None:
                before_inventory.append(inv_before)

            summary_products.append(
                {
                    "key": spec["key"],
                    "codigo": codigo_final,
                    "nome": spec["nome"],
                    "tipo": spec["tipo"],
                    "preco": float(product_model.preco),
                    "preco_origem": preco_origem,
                    "product_action": action,
                    "inventory_action": inventory_action,
                }
            )

        journal = {
            "schema": "gasflow.main-stock-journal/v1",
            "batch_id": batch_id,
            "created_at": _iso(now),
            "tenant_id": tenant_id,
            "backend": backend,
            "database": database,
            "changes": changes,
        }

        result = {
            "applied": bool(apply and changes),
            "changed": bool(changes),
            "dry_run": not apply,
            "tenant_id": tenant_id,
            "backend": backend,
            "database": database,
            "batch_id": batch_id,
            "products": summary_products,
            "changes_count": len(changes),
            "changes": changes,
            "journal": journal,
        }

        if not apply:
            db.rollback()
            return result

        if not changes:
            # Nada a alterar: idempotente, sem auditoria/journal novos.
            db.rollback()
            return result

        audit = _next_audit_row(
            tenant_id=tenant_id,
            action=ACTION_APPLY,
            batch_id=batch_id,
            source=source,
            backend=backend,
            details={
                "source": source,
                "products": summary_products,
                "changes_count": len(changes),
            },
            before={"products": before_products, "inventory": before_inventory},
            after={"changes": changes},
        )
        db.add(audit)
        db.commit()
        return result


def _inventory_has_balance(row: InventoryModel) -> bool:
    return any(
        int(getattr(row, field) or 0) != 0
        for field in (
            "quantity",
            "reserved_quantity",
            "in_transit_quantity",
            "pending_inspection_quantity",
            "quantity_full",
            "quantity_empty",
        )
    )


def _ensure_inventory_references_absent(db: Session, tenant_id: str, code: str) -> None:
    if db.query(StockMovementModel).filter(StockMovementModel.product_codigo == code).first():
        raise ValueError(
            f"Rollback recusado: produto {code} já possui movimentações de estoque."
        )
    if (
        db.query(StockReservationModel)
        .filter(
            StockReservationModel.tenant_id == tenant_id,
            StockReservationModel.product_codigo == code,
        )
        .first()
    ):
        raise ValueError(f"Rollback recusado: produto {code} já possui reservas.")
    if db.query(StockReturnModel).filter(
        StockReturnModel.tenant_id == tenant_id,
        StockReturnModel.product_codigo == code,
    ).first():
        raise ValueError(f"Rollback recusado: produto {code} já possui devoluções.")
    if db.query(StockConferenceItemModel).filter(
        StockConferenceItemModel.tenant_id == tenant_id,
        StockConferenceItemModel.product_codigo == code,
    ).first():
        raise ValueError(f"Rollback recusado: produto {code} já possui conferências.")


def _ensure_product_references_absent(db: Session, tenant_id: str, code: str) -> None:
    if (
        db.query(InventoryModel)
        .filter(
            InventoryModel.tenant_id == tenant_id,
            InventoryModel.product_codigo == code,
        )
        .first()
    ):
        raise ValueError(f"Rollback recusado: produto {code} ainda possui inventário.")
    if db.query(StockMovementModel).filter(StockMovementModel.product_codigo == code).first():
        raise ValueError(f"Rollback recusado: produto {code} já possui movimentações.")
    if db.query(OrderItemModel).filter(OrderItemModel.product_codigo == code).first():
        raise ValueError(f"Rollback recusado: produto {code} já aparece em pedidos.")
    if (
        db.query(StockReservationModel)
        .filter(
            StockReservationModel.tenant_id == tenant_id,
            StockReservationModel.product_codigo == code,
        )
        .first()
    ):
        raise ValueError(f"Rollback recusado: produto {code} já possui reservas.")
    if db.query(StockReturnModel).filter(
        StockReturnModel.tenant_id == tenant_id,
        StockReturnModel.product_codigo == code,
    ).first():
        raise ValueError(f"Rollback recusado: produto {code} já possui devoluções.")
    if db.query(StockConferenceItemModel).filter(
        StockConferenceItemModel.tenant_id == tenant_id,
        StockConferenceItemModel.product_codigo == code,
    ).first():
        raise ValueError(f"Rollback recusado: produto {code} já possui conferências.")


def _revert_created_inventory(
    db: Session,
    tenant_id: str,
    created_inv: List[Dict[str, Any]],
    reverted: List[Dict[str, Any]],
) -> None:
    for change in created_inv:
        code = str(change["product_codigo"])
        row = (
            db.query(InventoryModel)
            .filter(
                InventoryModel.tenant_id == tenant_id,
                InventoryModel.product_codigo == code,
                InventoryModel.id == change.get("inventory_id"),
            )
            .first()
        )
        if row is None:
            reverted.append(
                {"type": "create_inventory", "product_codigo": code, "action": "absent"}
            )
            continue
        if _inventory_has_balance(row):
            raise ValueError(
                f"Rollback recusado: inventário {code} possui saldo/reserva diferente de zero."
            )
        _ensure_inventory_references_absent(db, tenant_id, code)
        db.delete(row)
        db.flush()
        reverted.append(
            {"type": "create_inventory", "product_codigo": code, "action": "deleted"}
        )


def _revert_created_products(
    db: Session,
    tenant_id: str,
    created_prod: List[Dict[str, Any]],
    reverted: List[Dict[str, Any]],
) -> None:
    for change in created_prod:
        code = str(change["codigo"])
        row = (
            db.query(ProductModel)
            .filter(
                ProductModel.tenant_id == tenant_id,
                ProductModel.codigo == code,
                ProductModel.id == change.get("product_id"),
            )
            .first()
        )
        if row is None:
            reverted.append({"type": "create_product", "codigo": code, "action": "absent"})
            continue
        _ensure_product_references_absent(db, tenant_id, code)
        db.delete(row)
        db.flush()
        reverted.append({"type": "create_product", "codigo": code, "action": "deleted"})


def _revert_renames(
    db: Session,
    tenant_id: str,
    renames: List[Dict[str, Any]],
    reverted: List[Dict[str, Any]],
) -> None:
    for change in renames:
        code = str(change["codigo"])
        row = (
            db.query(ProductModel)
            .filter(
                ProductModel.tenant_id == tenant_id,
                ProductModel.codigo == code,
                ProductModel.id == change.get("product_id"),
            )
            .first()
        )
        if row is None:
            raise ValueError(f"Rollback recusado: produto renomeado {code} não existe mais.")
        expected_after = str((change.get("after") or {}).get("nome") or "")
        if row.nome != expected_after:
            raise ValueError(
                f"Rollback recusado: nome atual de {code} difere do nome aplicado "
                "pelo lote (alteração posterior detectada)."
            )
        before = change.get("before") or {}
        row.nome = str(before.get("nome"))
        updated_at = before.get("updated_at")
        if updated_at:
            try:
                row.updated_at = datetime.fromisoformat(str(updated_at))
            except ValueError:
                row.updated_at = datetime.utcnow()
        else:
            row.updated_at = datetime.utcnow()
        db.flush()
        reverted.append(
            {
                "type": "rename_product",
                "codigo": code,
                "action": "restored",
                "nome": row.nome,
            }
        )


def rollback_main_stock(
    engine: Engine,
    journal: Dict[str, Any],
    *,
    source: str = "cli",
) -> Dict[str, Any]:
    """Desfaz um lote de ``ensure_main_stock`` registrado no journal.

    Segurança: só remove inventário criado se todos os saldos forem zero e não
    houver movimentações/reservas/devoluções/conferências/ordens usando o
    código; só remove produto criado se não restar inventário nem referências.
    """
    backend = engine.url.get_backend_name()
    database = engine.url.database
    tenant_id = str(journal.get("tenant_id") or DEFAULT_TENANT_ID)
    changes = list(journal.get("changes") or [])
    batch_id = str(journal.get("batch_id") or uuid4())

    if not changes:
        return {
            "applied": False,
            "changed": False,
            "tenant_id": tenant_id,
            "backend": backend,
            "database": database,
            "batch_id": batch_id,
            "message": "Journal sem alterações; nada a reverter.",
        }

    # Ordem inversa: inventário criado -> produto criado -> renomeações.
    created_inv = [c for c in changes if c.get("type") == "create_inventory"]
    created_prod = [c for c in changes if c.get("type") == "create_product"]
    renames = [c for c in changes if c.get("type") == "rename_product"]
    reverted: List[Dict[str, Any]] = []

    with Session(engine) as db:
        _require_tables(engine)
        _revert_created_inventory(db, tenant_id, created_inv, reverted)
        _revert_created_products(db, tenant_id, created_prod, reverted)
        _revert_renames(db, tenant_id, renames, reverted)

        rollback_batch = str(uuid4())
        audit = _next_audit_row(
            tenant_id=tenant_id,
            action=ACTION_ROLLBACK,
            batch_id=rollback_batch,
            source=source,
            backend=backend,
            details={
                "source": source,
                "rolled_back_batch_id": batch_id,
                "reverted_count": len(reverted),
            },
            before={"journal_batch_id": batch_id, "changes": changes},
            after={"reverted": reverted},
        )
        db.add(audit)
        db.commit()

    return {
        "applied": True,
        "changed": bool(reverted),
        "tenant_id": tenant_id,
        "backend": backend,
        "database": database,
        "rolled_back_batch_id": batch_id,
        "rollback_batch_id": rollback_batch,
        "reverted": reverted,
        "reverted_count": len(reverted),
    }
