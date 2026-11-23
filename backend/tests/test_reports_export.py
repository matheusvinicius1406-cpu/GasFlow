"""Exportações do relatório de período: CSV e XLSX com filtros e permissão."""

import io
import zipfile
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_token(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200
    return res.json()["token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


class TestPeriodExport:
    def test_csv_respeita_filtro_e_traz_totais(self, client, admin_token):
        res = client.get(
            "/finance/reports/period.csv",
            params={"from": "2026-06-10", "to": "2026-06-12"},
            headers=_auth(admin_token),
        )
        assert res.status_code == 200, res.text
        assert res.headers["content-type"].startswith("text/csv")
        assert "relatorio_2026-06-10_a_2026-06-12.csv" in res.headers["content-disposition"]

        text = res.content.decode("utf-8-sig")
        lines = text.splitlines()
        assert lines[0] == "Data;Recebimentos;Despesas;Resultado"
        assert lines[1].startswith("2026-06-10;")
        assert lines[3].startswith("2026-06-12;")
        assert lines[4].startswith("TOTAL;")
        assert len(lines) == 5  # cabeçalho + 3 dias + total

    def test_xlsx_tem_abas_e_valores(self, client, admin_token):
        res = client.get(
            "/finance/reports/period.xlsx",
            params={"from": "2026-06-10", "to": "2026-06-12"},
            headers=_auth(admin_token),
        )
        assert res.status_code == 200, res.text
        assert res.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

        with zipfile.ZipFile(io.BytesIO(res.content)) as zf:
            names = zf.namelist()
            assert "xl/workbook.xml" in names
            assert "xl/worksheets/sheet1.xml" in names
            assert "xl/worksheets/sheet2.xml" in names
            workbook = zf.read("xl/workbook.xml").decode()
            assert 'name="Resumo"' in workbook
            assert 'name="Diario"' in workbook
            diario = zf.read("xl/worksheets/sheet2.xml").decode()
            assert "2026-06-10" in diario
            assert "2026-06-12" in diario
            assert "TOTAL" in diario

    def test_csv_fecha_com_json_do_mesmo_periodo(self, client, admin_token):
        params = {"from": "2026-06-10", "to": "2026-06-12"}
        summary = client.get("/finance/reports/period", params=params, headers=_auth(admin_token))
        assert summary.status_code == 200, summary.text
        data = summary.json()

        res = client.get("/finance/reports/period.csv", params=params, headers=_auth(admin_token))
        assert res.status_code == 200, res.text
        lines = res.content.decode("utf-8-sig").splitlines()

        # Cabeçalho + um dia por item da série + TOTAL.
        assert len(lines) == len(data["daily"]) + 2
        total = lines[-1].split(";")
        assert total[0] == "TOTAL"
        assert Decimal(total[1].replace(",", ".")) == Decimal(str(data["total_receipts"]))
        assert Decimal(total[2].replace(",", ".")) == Decimal(str(data["total_expenses"]))
        assert Decimal(total[3].replace(",", ".")) == Decimal(str(data["net_result"]))

        # Cada linha diária corresponde ao JSON, na mesma ordem.
        for line, day in zip(lines[1:-1], data["daily"]):
            values = line.split(";")
            assert values[0] == day["date"]
            assert Decimal(values[1].replace(",", ".")) == Decimal(str(day["receipts"]))
            assert Decimal(values[2].replace(",", ".")) == Decimal(str(day["expenses"]))
            assert Decimal(values[3].replace(",", ".")) == Decimal(str(day["net_result"]))

    def test_export_sem_token_e_401(self, client):
        assert client.get("/finance/reports/period.csv").status_code == 401
        assert client.get("/finance/reports/period.xlsx").status_code == 401

    def test_periodo_invalido_e_400(self, client, admin_token):
        res = client.get(
            "/finance/reports/period.csv",
            params={"from": "2026-06-12", "to": "2026-06-10"},
            headers=_auth(admin_token),
        )
        assert res.status_code == 400, res.text
