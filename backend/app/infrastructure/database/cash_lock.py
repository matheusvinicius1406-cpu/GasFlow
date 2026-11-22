"""Serialização das operações que leem o saldo de caixa e gravam movimento.

O saldo é o `balance_after` do último `cash_movements`. Duas operações
diferentes podem ler o mesmo saldo antes de qualquer uma gravar, produzindo
`balance_after` divergente. A correção é um lock mantido até o commit:

- PostgreSQL (banco oficial): `pg_advisory_xact_lock`, liberado pelo próprio
  banco no commit/rollback. Funciona entre conexões, workers e processos.
- SQLite (testes/dev): `RLock` por tenant no processo. SQLite não tem advisory
  lock; chamar `BEGIN IMMEDIATE` no meio de uma sessão já aberta quebraria os
  demais fluxos. O lock de processo serializa threads do mesmo processo, que é
  o cenário da suíte — não é semântica de bloqueio entre processos.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import text
from sqlalchemy.orm import Session

_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def _process_lock(key: str) -> threading.RLock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


@contextmanager
def cash_balance_lock(db: Session, tenant_id: str | None) -> Iterator[None]:
    """Mantém o lock do caixa até o commit/rollback da transação."""
    key = f"gasflow:cash:{tenant_id or 'default'}"

    if db.get_bind().dialect.name == "postgresql":
        # hashtextextended dá uma chave bigint estável por tenant. O lock é de
        # transação: não precisa (e não deve) ser liberado manualmente.
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": key},
        )
        yield
        return

    lock = _process_lock(key)
    # RLock é reentrante: o endpoint pode segurar o lock enquanto o caso de uso
    # (commit=False) também entra. O lock externo só sai depois do commit final.
    lock.acquire()
    try:
        yield
    finally:
        lock.release()
