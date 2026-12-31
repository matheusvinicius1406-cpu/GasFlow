"""Fixtures de pedidos reais para testes de pagamento.

Cria cliente + produto + pedido persistidos via API (tenant default) para que
o endpoint `POST /payments/` derive o valor do pedido, sem fallback de amount.
"""

import uuid


def create_persisted_order(client, headers, total=100.0, product_code=None, quantity=1):
    """Cria um pedido real e devolve (order_codigo, product_codigo)."""
    suffix = uuid.uuid4().hex[:8]
    client_resp = client.post(
        "/clients/",
        json={
            "nome": f"OrderFixture {suffix}",
            "telefone": f"119{int(uuid.uuid4().int % 100000000):08d}",
            "rua": "Rua Teste",
            "numero": "1",
            "bairro": "Centro",
        },
        headers=headers,
    )
    assert client_resp.status_code == 200, client_resp.text
    client_codigo = client_resp.json()["codigo"]

    prod_resp = client.post(
        "/products/",
        json={
            "nome": f"Fixture Product {suffix}",
            "preco": total,
            "tipo": "GAS",
        },
        headers=headers,
    )
    assert prod_resp.status_code == 200, prod_resp.text
    product_codigo = prod_resp.json()["codigo"]

    stock_resp = client.post(
        f"/inventory/{product_codigo}/entries",
        json={"quantity": 100},
        headers=headers,
    )
    assert stock_resp.status_code == 200, stock_resp.text

    order_resp = client.post(
        "/orders/",
        json={
            "client_codigo": client_codigo,
            "items": [{"product_codigo": product_codigo, "quantity": quantity}],
        },
        headers=headers,
    )
    assert order_resp.status_code == 200, order_resp.text
    return order_resp.json()["codigo"], product_codigo
