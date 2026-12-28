#!/usr/bin/env python3
"""CLI de reconciliação do estoque principal (tenant `default`).

Uso (dry-run por padrão, sem alterar nada):
    python scripts/maintenance/reconcile_main_stock.py --sqlite-path <arquivo.db>
    python scripts/maintenance/reconcile_main_stock.py --database-url postgresql+...

Aplicar (idempotente, com auditoria + journal para rollback):
    python scripts/maintenance/reconcile_main_stock.py --sqlite-path <arquivo.db> --apply \
        --journal-out <journal.json>

Reverter um lote (recusa se o estoque já foi movimentado):
    python scripts/maintenance/reconcile_main_stock.py --sqlite-path <arquivo.db> \
        --rollback <journal.json>

No container do backend, sem argumentos de banco, usa DATABASE_URL do ambiente.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Permite executar tanto do repositório quanto copiado para /tmp no container.
_ROOT = Path(__file__).resolve()
_CANDIDATES = [Path("/app")]
for parent in _ROOT.parents:
    _CANDIDATES.append(parent / "backend")
for candidate in _CANDIDATES:
    if (candidate / "app").is_dir() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from sqlalchemy import create_engine  # noqa: E402

from app.infrastructure.database.main_stock_bootstrap import (  # noqa: E402
    DEFAULT_TENANT_ID,
    ensure_main_stock,
    rollback_main_stock,
)


def _build_engine(args: argparse.Namespace):
    if args.sqlite_path:
        path = Path(args.sqlite_path).expanduser().resolve()
        if not path.is_file():
            raise SystemExit(f"Arquivo SQLite não encontrado: {path}")
        url = f"sqlite:///{path.as_posix()}"
        return create_engine(url, connect_args={"check_same_thread": False})
    database_url = args.database_url or os.environ.get("DATABASE_URL")
    if not database_url:
        raise SystemExit("Informe --sqlite-path, --database-url ou defina DATABASE_URL.")
    return create_engine(database_url, pool_pre_ping=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Garante os 2 produtos canônicos (água 20 L e P13) e inventário "
            "zerado no estoque principal (tenant default), de forma idempotente. "
            "O P45 aposentado não é criado nem reativado; seu histórico é preservado."
        )
    )
    parser.add_argument("--sqlite-path", help="Caminho do arquivo SQLite (Desktop).")
    parser.add_argument("--database-url", help="URL SQLAlchemy (ex.: PostgreSQL).")
    parser.add_argument("--tenant", default=DEFAULT_TENANT_ID, help="Tenant alvo (default).")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Aplica as alterações (sem isso, apenas simula/dry-run).",
    )
    parser.add_argument(
        "--journal-out",
        help="Grava o journal JSON do lote aplicado neste caminho.",
    )
    parser.add_argument(
        "--rollback",
        metavar="JOURNAL_JSON",
        help="Reverte um lote previamente aplicado a partir do journal JSON.",
    )
    parser.add_argument(
        "--source",
        default="cli",
        help="Rótulo de origem registrado na auditoria (ex.: host, container, desktop).",
    )
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    engine = _build_engine(args)
    try:
        if args.rollback:
            journal_path = Path(args.rollback).expanduser().resolve()
            if not journal_path.is_file():
                raise SystemExit(f"Journal não encontrado: {journal_path}")
            journal = json.loads(journal_path.read_text(encoding="utf-8"))
            result = rollback_main_stock(engine, journal, source=args.source)
        else:
            if args.tenant != DEFAULT_TENANT_ID:
                raise SystemExit("Somente o tenant oficial 'default' é permitido nesta operação.")
            result = ensure_main_stock(
                engine,
                tenant_id=args.tenant,
                apply=bool(args.apply),
                source=args.source,
            )
            if args.apply and result.get("changed") and args.journal_out:
                out_path = Path(args.journal_out).expanduser().resolve()
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(
                    json.dumps(result["journal"], ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                result = {**result, "journal_out": str(out_path)}
    finally:
        engine.dispose()

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
