"""Probe black-box de isolamento multi-tenant — Marco 5 (M2.16).

Executa contra a API **real** do laboratório (PostgreSQL real, sem mocks):
cria dois tenants sintéticos, dados em ambos e tenta acesso cruzado por
token, por identificador e por injeção de `tenant_id` no payload.

Uso (dentro do container backend do LAB):

    python scripts/lab_m2_isolation_probe.py

Variáveis: ``ADMIN_PASSWORD`` (obrigatória, já presente no container) e
``PROBE_BASE`` (default ``http://127.0.0.1:8000``).

Saída: linhas PASS/FAIL e um JSON final; exit code 1 se qualquer check falhar.
Nenhuma credencial é impressa.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("PROBE_BASE", "http://127.0.0.1:8000")
ADMIN_USER = os.environ.get("PROBE_ADMIN_USER", "admin")
ADMIN_PW = os.environ.get("ADMIN_PASSWORD", "")
RUN = str(int(time.time()))

results: list[dict] = []


def call(method: str, path: str, token: str | None = None, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode() or "{}"
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode() or "{}"
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"detail": raw[:300]}
        return exc.code, payload
    except Exception as exc:  # conexão recusada, timeout etc.
        return 0, {"detail": repr(exc)}


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append({"check": name, "ok": bool(ok), "detail": detail[:400]})
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else " :: " + detail[:300]))


def login(username: str, password: str, platform: str = "desktop"):
    status, body = call(
        "POST", "/auth/login", body={"username": username, "password": password, "platform": platform}
    )
    return status, body


def main() -> int:
    if not ADMIN_PW:
        print("FAIL ADMIN_PASSWORD ausente no ambiente")
        return 2

    ta, tb = f"iso-a-{RUN}", f"iso-b-{RUN}"
    ua, ub = f"adm-a-{RUN}", f"adm-b-{RUN}"
    pw = "LabIso#2026"

    status, body = login(ADMIN_USER, ADMIN_PW)
    bootstrap = body.get("access_token") or body.get("token")
    check("bootstrap login (platform admin)", status == 200 and bool(bootstrap), f"HTTP {status} {body.get('detail','')}")
    if not bootstrap:
        return 1

    # ── Tenants ────────────────────────────────────────────
    for tid in (ta, tb):
        st, b = call("POST", "/auth/tenants", bootstrap, {"tenant_id": tid, "name": f"LAB {tid}"})
        check(f"criar tenant {tid}", st == 200 and b.get("success"), f"HTTP {st} {b}")

    st, b = call("POST", "/auth/tenants", bootstrap, {"tenant_id": ta, "name": "dup"})
    check("tenant duplicado recusado", st == 400, f"HTTP {st} {b}")

    # ── Administradores de cada tenant ─────────────────────
    users = {}
    for username, tid in ((ua, ta), (ub, tb)):
        st, b = call(
            "POST",
            "/auth/users",
            bootstrap,
            {
                "username": username,
                "email": f"{username}@lab.local",
                "password": pw,
                "display_name": username,
                "role": "ADMIN",
                "tenant_id": tid,
            },
        )
        users[username] = b.get("user_id")
        check(f"criar admin {username} no tenant {tid}", st == 200 and b.get("success"), f"HTTP {st} {b}")

    tok = {}
    for username in (ua, ub):
        st, b = login(username, pw)
        tok[username] = b.get("access_token") or b.get("token")
        check(f"login {username}", st == 200 and bool(tok[username]), f"HTTP {st} {b.get('detail','')}")

    ta_tok, tb_tok = tok[ua], tok[ub]
    if not ta_tok or not tb_tok:
        return 1

    st, me = call("GET", "/auth/me", ta_tok)
    check("tenant do token A é o A", st == 200 and me.get("tenant_id") == ta, f"HTTP {st} {me}")
    st, me = call("GET", "/auth/me", tb_tok)
    check("tenant do token B é o B", st == 200 and me.get("tenant_id") == tb, f"HTTP {st} {me}")

    # ── Clientes ───────────────────────────────────────────
    shared_phone = f"1199{RUN[-8:]}"
    client = {}
    for label, (t, phone) in {"a": (ta_tok, shared_phone), "b": (tb_tok, shared_phone)}.items():
        st, b = call(
            "POST",
            "/clients/",
            t,
            {
                "nome": f"Cliente {label.upper()} {RUN}",
                "telefone": phone,
                "rua": "Rua LAB",
                "numero": "100",
                "bairro": "Centro",
            },
        )
        client[label] = b.get("codigo")
        check(f"cliente {label} criado", st == 200 and bool(client[label]), f"HTTP {st} {b}")

    st, b = call(
        "POST",
        "/clients/",
        ta_tok,
        {"nome": "Dup telefone", "telefone": shared_phone, "rua": "R", "numero": "1", "bairro": "B"},
    )
    check("mesmo telefone no MESMO tenant recusado", st == 409, f"HTTP {st} {b}")

    st, b = call("GET", f"/clients/?q={shared_phone}", ta_tok)
    items = b.get("items", []) if isinstance(b, dict) else []
    check(
        "lista de clientes A contém só o cliente A",
        st == 200 and len(items) == 1 and items[0].get("codigo") == client["a"],
        f"HTTP {st} items={[i.get('codigo') for i in items]}",
    )

    check(
        "IDs locais colidem entre tenants (mesmo código, registros distintos)",
        client["a"] == client["b"],
        f"A={client['a']} B={client['b']}",
    )

    st, b = call("GET", f"/clients/{client['a']}", ta_tok)
    check(
        "A lê o próprio cliente no código colidente (não o de B)",
        st == 200 and b.get("telefone") == shared_phone and "Cliente A" in b.get("nome", ""),
        f"HTTP {st} {b}",
    )

    # B ganha um segundo cliente (código 000002) que não existe em A.
    st, b = call(
        "POST",
        "/clients/",
        tb_tok,
        {"nome": "Cliente B2", "telefone": f"1166{RUN[-8:]}", "rua": "R", "numero": "2", "bairro": "B"},
    )
    only_b = b.get("codigo")
    check("cliente exclusivo de B criado", st == 200 and bool(only_b), f"HTTP {st} {b}")

    st, b = call("GET", f"/clients/{only_b}", ta_tok)
    check("IDOR: código existente só em B → 404 em A", st == 404, f"HTTP {st} {b}")

    st, b = call("PATCH", f"/clients/{only_b}/disable", ta_tok)
    check("IDOR: A não desativa cliente que só existe em B", st == 404, f"HTTP {st} {b}")
    st, b = call("GET", f"/clients/{only_b}", tb_tok)
    check("cliente de B continua íntegro após tentativa de A", st == 200 and b.get("ativo") is True, f"HTTP {st} {b}")

    tamper_phone = f"1188{RUN[-8:]}"
    st, b = call(
        "POST",
        "/clients/",
        ta_tok,
        {
            "nome": "Cliente tamper",
            "telefone": tamper_phone,
            "rua": "Rua LAB",
            "numero": "7",
            "bairro": "Centro",
            "tenant_id": tb,  # deve ser ignorado
        },
    )
    check("POST com tenant_id no corpo é aceito sem trocar de tenant", st == 200, f"HTTP {st} {b}")
    st, b = call("GET", f"/clients/?q={tamper_phone}", tb_tok)
    b_items = b.get("items", []) if isinstance(b, dict) else []
    check("tenant_id injetado NÃO vaza para o tenant B", st == 200 and b_items == [], f"HTTP {st} {b_items}")
    st, b = call("GET", f"/clients/?q={tamper_phone}", ta_tok)
    a_items = b.get("items", []) if isinstance(b, dict) else []
    check("registro com tenant_id injetado nasce no tenant A", st == 200 and len(a_items) == 1, f"HTTP {st} {b_items}")

    # ── Produtos e pedidos ─────────────────────────────────
    product = {}
    for label, t in (("a", ta_tok), ("b", tb_tok)):
        st, b = call(
            "POST", "/products/", t, {"nome": f"Botijao {label.upper()} {RUN}", "tipo": "GAS", "preco": 100.0, "estoque": 10}
        )
        product[label] = b.get("codigo")
        check(f"produto {label} criado", st == 200 and bool(product[label]), f"HTTP {st} {b}")
        # Pedido valida o inventário (FASE 7.1), não Product.estoque.
        st, b = call("POST", f"/inventory/{product[label]}/entries", t, {"quantity": 10, "reason": "LAB probe"})
        check(f"entrada de estoque {label}", st == 200, f"HTTP {st} {b}")

    st, b = call("GET", "/products/", ta_tok)
    prod_items = b if isinstance(b, list) else (b.get("items") or [])
    prod_codes = [i.get("codigo") for i in prod_items] if isinstance(prod_items, list) else []
    prod_names = [i.get("nome") for i in prod_items] if isinstance(prod_items, list) else []
    check(
        "catálogo A não contém produto de B",
        st == 200 and any(f"A {RUN}" in n for n in prod_names) and not any(f"B {RUN}" in n for n in prod_names),
        f"HTTP {st} names={prod_names}",
    )

    order = {}
    for label, t in (("a", ta_tok), ("b", tb_tok)):
        st, b = call(
            "POST",
            "/orders/",
            t,
            {
                "client_codigo": client[label],
                "items": [{"product_codigo": product[label], "quantity": 1}],
                "payment_method": "CASH",
            },
        )
        order[label] = b.get("codigo")
        check(f"pedido {label} criado", st == 200 and bool(order[label]), f"HTTP {st} {b}")

    st, b = call("GET", f"/orders/{order['a']}", ta_tok)
    check(
        "A lê o próprio pedido no código colidente (não o de B)",
        st == 200 and b.get("client_codigo") == client["a"],
        f"HTTP {st} {b}",
    )

    # Segundo pedido só em B → A não pode enxergar por enumeração.
    st, b = call(
        "POST",
        "/orders/",
        tb_tok,
        {"client_codigo": client["b"], "items": [{"product_codigo": product["b"], "quantity": 1}], "payment_method": "CASH"},
    )
    order_only_b = b.get("codigo")
    check("pedido exclusivo de B criado", st == 200 and bool(order_only_b), f"HTTP {st} {b}")

    st, b = call("GET", f"/orders/{order_only_b}", ta_tok)
    check("IDOR: A lê pedido que só existe em B", st == 404, f"HTTP {st} {b}")

    st, b = call("PATCH", f"/orders/{order_only_b}/status", ta_tok, {"status": "CONFIRMED"})
    check(
        "IDOR: A altera status de pedido que só existe em B",
        st in (404, 422) and "não encontrado" in json.dumps(b, ensure_ascii=False),
        f"HTTP {st} {b}",
    )

    st, b = call("GET", "/orders/", ta_tok)
    o_items = b if isinstance(b, list) else b.get("items", [])
    o_codes = [i.get("codigo") for i in o_items]
    check(
        "lista de pedidos A não contém o pedido exclusivo de B",
        st == 200 and order["a"] in o_codes and order_only_b not in o_codes,
        f"HTTP {st} codes={o_codes}",
    )

    # ── Entregadores e entregas ────────────────────────────
    driver = {}
    for label, t in (("a", ta_tok), ("b", tb_tok)):
        st, b = call(
            "POST",
            "/admin/drivers",
            t,
            {"name": f"Entregador {label.upper()} {RUN}", "phone": f"1177{RUN[-8:]}", "username": f"drv-{label}-{RUN}"},
        )
        driver[label] = b
        check(f"entregador {label} criado", st == 201 and b.get("driver_id"), f"HTTP {st} {b}")

    st, b = call("GET", "/admin/drivers", ta_tok)
    d_items = b.get("drivers", b.get("items", b if isinstance(b, list) else []))
    d_users = [i.get("username") or i.get("name") for i in d_items] if isinstance(d_items, list) else []
    check(
        "lista de entregadores A não contém entregador B",
        st == 200 and f"drv-a-{RUN}" in d_users and f"drv-b-{RUN}" not in d_users,
        f"HTTP {st} users={d_users}",
    )

    delivery = {}
    for label, t in (("a", ta_tok), ("b", tb_tok)):
        st, b = call(
            "POST",
            "/delivery/deliveries",
            t,
            {
                "order_id": order[label],
                "customer_codigo": client[label],
                "customer_name": f"Cliente {label.upper()}",
                "address": {"rua": "Rua LAB", "numero": "100", "bairro": "Centro"},
            },
        )
        delivery[label] = (b.get("delivery") or {}).get("delivery_id") or (b.get("delivery") or {}).get("id")
        check(f"entrega {label} criada", st == 200 and bool(delivery[label]), f"HTTP {st} {b}")

    st, b = call("GET", "/delivery/deliveries", ta_tok)
    dl_items = b.get("deliveries", b.get("items", b if isinstance(b, list) else []))
    check(
        "entregas visíveis para A não incluem a de B",
        st == 200 and all(i.get("delivery_id") != delivery["b"] for i in dl_items),
        f"HTTP {st}",
    )

    drv_tok = None
    drv_user = f"drv-a-{RUN}"
    drv_pw = driver["a"]["temporary_password"]
    st, b = login(drv_user, drv_pw, platform="mobile")
    first_tok = b.get("access_token") or b.get("token")
    check("login do entregador A", st == 200 and bool(first_tok), f"HTTP {st} {b.get('detail','')}")

    # Primeiro acesso exige troca de senha (must_change_password) — fluxo real.
    drv_new_pw = "LabDrv#2026"
    st, b = call("POST", "/auth/change-password", first_tok, {"current_password": drv_pw, "new_password": drv_new_pw})
    check("entregador A troca a senha inicial", st == 200, f"HTTP {st} {b}")
    st, b = login(drv_user, drv_new_pw, platform="mobile")
    drv_tok = b.get("access_token") or b.get("token")
    check("login do entregador A após troca de senha", st == 200 and bool(drv_tok), f"HTTP {st} {b.get('detail','')}")

    if drv_tok:
        st, b = call("GET", "/delivery/deliveries", drv_tok)
        listed = b.get("deliveries", []) if isinstance(b, dict) else []
        check(
            "entregador A, ao listar /delivery/deliveries, só vê entregas do tenant A",
            st in (200, 403) and all(d.get("tenant_id") == ta for d in listed),
            f"HTTP {st} tenants={[d.get('tenant_id') for d in listed]}",
        )

        st, b = call("GET", "/driver/deliveries", drv_tok)
        own = b.get("deliveries", b.get("items", b if isinstance(b, list) else []))
        check(
            "lista do entregador A não inclui entrega de outro tenant",
            st == 200 and all(i.get("delivery_id") != delivery["b"] for i in own),
            f"HTTP {st} {b}",
        )

    # ── Usuários / membership ──────────────────────────────
    st, b = call("GET", "/admin/users", ta_tok)
    u_items = b.get("users", b.get("items", b if isinstance(b, list) else []))
    u_names = [u.get("username") for u in u_items] if isinstance(u_items, list) else []
    check(
        "lista de usuários A não contém admin B",
        st == 200 and ub not in u_names,
        f"HTTP {st} names={u_names}",
    )

    st, b = call("POST", f"/admin/users/{users[ub]}/deactivate", ta_tok)
    check("A desativa usuário de B", st == 404, f"HTTP {st} {b}")
    # Sem novo login: evita consumir o rate limit de login e prova que a
    # sessão/membership de B continua válida após a tentativa de A.
    st, b = call("GET", "/auth/me", tb_tok)
    check(
        "admin B continua ativo após tentativa de A",
        st == 200 and b.get("status") == "ACTIVE",
        f"HTTP {st} {b.get('status')}",
    )

    # ── Revogação de sessão ────────────────────────────────
    st, b = call("POST", "/auth/logout", ta_tok)
    check("logout de A", st == 200, f"HTTP {st} {b}")
    st, b = call("GET", "/auth/me", ta_tok)
    check("token revogado de A é recusado", st == 401, f"HTTP {st} {b}")
    st, b = call("GET", "/auth/me", tb_tok)
    check("sessão de B segue válida", st == 200, f"HTTP {st}")

    # ── Resumo ─────────────────────────────────────────────
    passed = sum(1 for r in results if r["ok"])
    failed = len(results) - passed
    summary = {
        "run": RUN,
        "tenants": [ta, tb],
        "checks": len(results),
        "passed": passed,
        "failed": failed,
        "results": results,
    }
    print("\n" + json.dumps(summary, ensure_ascii=False))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
