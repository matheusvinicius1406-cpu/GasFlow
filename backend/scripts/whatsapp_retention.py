#!/usr/bin/env python
"""Job de retenção de conversas do WhatsApp (P0 proteção de dados).

Roda DENTRO do backend (docker exec), porque fala com o PostgreSQL pelo
mesmo engine da aplicação. O banco SQLite do gateway nunca é aberto aqui.

Uso:
    python /app/scripts/whatsapp_retention.py --days 7 --json        # simulação
    python /app/scripts/whatsapp_retention.py --days 7 --apply --confirm PRUNE --json

Exit:
    0 = executou/planejou sem erro
    2 = confirmação ausente (nada foi apagado)
    1 = falha
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Executado como arquivo: garante o pacote da aplicação no sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.application.whatsapp.retention_service import (  # noqa: E402
    CONFIRMATION_TOKEN,
    WhatsAppRetentionService,
)
from app.domain.whatsapp.retention import RetentionPolicy  # noqa: E402
from app.infrastructure.database.init_db import engine  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Retenção de conversas do WhatsApp")
    parser.add_argument("--days", type=int, default=int(os.getenv("WHATSAPP_RETENTION_DAYS", "7")))
    parser.add_argument("--tenant", default=os.getenv("GASFLOW_TENANT_ID", "default"))
    parser.add_argument("--apply", action="store_true", help="executa (padrão: simulação)")
    parser.add_argument("--confirm", default="", help=f"token obrigatório para --apply ({CONFIRMATION_TOKEN})")
    parser.add_argument("--actor", default="system:whatsapp-retention")
    parser.add_argument("--reason", default="retenção automática de conversas encerradas")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.days < 1:
        print("days deve ser >= 1", file=sys.stderr)
        return 1

    from sqlalchemy.orm import Session as DBSession

    db = DBSession(bind=engine)
    try:
        service = WhatsAppRetentionService(db, args.tenant, RetentionPolicy(days=args.days))
        if args.apply:
            if args.confirm != CONFIRMATION_TOKEN:
                print(
                    f"confirmação ausente: use --confirm {CONFIRMATION_TOKEN} (nada foi apagado)",
                    file=sys.stderr,
                )
                return 2
            result = service.apply(confirm=args.confirm, actor_id=args.actor, reason=args.reason)
        else:
            result = service.preview()
            result["status"] = "dry-run"
    finally:
        db.close()

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        counts = result.get("counts", result)
        print(json.dumps(counts, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
