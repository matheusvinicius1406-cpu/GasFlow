"""Espera limitada do banco no boot (init_db).

Um PostgreSQL que sai sujo faz crash recovery e responde "the database system is
starting up". O backend antes morria no import de `app.main` e o Docker entrava
em ciclo de restart. `_esperar_banco` dá uma janela curta e limitada para o banco
ficar pronto, e continua falhando depois dela.
"""

from __future__ import annotations

import pytest
from sqlalchemy.exc import OperationalError

from app.infrastructure.database.init_db import _erro_transitorio_de_banco, _esperar_banco


def _operational(message: str) -> OperationalError:
    return OperationalError("SELECT 1", {}, Exception(message))


class _Clock:
    """Relógio falso: cada sleep avança o tempo, sem esperar de verdade."""

    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_espera_quando_o_banco_ainda_esta_subindo() -> None:
    clock = _Clock()
    calls = {"n": 0}

    def connect() -> None:
        calls["n"] += 1
        if calls["n"] < 4:
            raise _operational('connection to server at "postgres" failed: FATAL:  the database system is starting up')

    assert _esperar_banco(budget_seconds=60, connect=connect, sleep=clock.sleep, clock=clock.monotonic)
    assert calls["n"] == 4, "a sonda precisa ser repetida até o banco aceitar"


def test_desiste_quando_o_prazo_acaba() -> None:
    clock = _Clock()

    def connect() -> None:
        raise _operational("connection refused")

    with pytest.raises(OperationalError):
        _esperar_banco(budget_seconds=5, connect=connect, sleep=clock.sleep, clock=clock.monotonic)
    assert clock.now >= 5, "a espera não pode passar do orçamento"


def test_erro_nao_transitorio_nao_espera() -> None:
    clock = _Clock()

    def connect() -> None:
        raise _operational('password authentication failed for user "gasflow"')

    with pytest.raises(OperationalError):
        _esperar_banco(budget_seconds=60, connect=connect, sleep=clock.sleep, clock=clock.monotonic)
    assert clock.slept == [], "credencial errada não melhora esperando"


def test_prazo_zero_nao_espera() -> None:
    def connect() -> None:  # pragma: no cover — não deve ser chamado
        raise AssertionError("não deveria sintonizar o banco")

    assert _esperar_banco(budget_seconds=0, connect=connect)


def test_classificacao_de_erros() -> None:
    assert _erro_transitorio_de_banco(_operational("FATAL:  the database system is starting up"))
    assert _erro_transitorio_de_banco(_operational("could not connect to server: Connection refused"))
    assert not _erro_transitorio_de_banco(_operational('relation "clients" does not exist'))
    assert not _erro_transitorio_de_banco(ValueError("qualquer outra coisa"))
