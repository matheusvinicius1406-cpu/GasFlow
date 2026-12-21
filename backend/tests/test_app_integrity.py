"""Guard de integridade do app — falha o CI quando algo fica órfão ou quebrado.

Cruza frontend ↔ backend ↔ desktop ↔ WhatsApp ↔ mobile ↔ banco para que nenhuma
tela fique sem endpoint, nenhuma rota fique sem link, nenhuma ponte IPC fique
sem handler e nenhum dado fique invisível. Roda no job `backend` do CI, junto do
pytest, em pull_request e push.

Exceções legítimas ficam em `tests/integrity_allowlist.json`, cada uma com
motivo — adicionar algo novo sem justificar faz o teste falhar.

Para ver o relatório completo (com os itens já previstos na allowlist):

    python -m tests.integrity_audit --report
"""

from tests import integrity_audit as audit


def test_app_integrity() -> None:
    findings = audit.collect_findings()
    pending = audit.unallowed(findings)

    detalhe = "; ".join(f"[{f.check}] {f.target} — {f.detail}" for f in pending)
    assert not pending, (
        f"{len(pending)} problema(s) de integridade fora da allowlist "
        f"(rode `python -m tests.integrity_audit --report`): {detalhe}"
    )


def test_nav_link_findings_root_link_does_not_mask_orphan_screen() -> None:
    """Regressão: o link "/" não pode fazer toda rota parecer linkada.

    A checagem de prefixo com `target="/"` aprovava qualquer tela
    (`"/automation".startswith("/")`), então telas sem entrada no menu nunca
    apareciam como `tela-sem-link`.
    """
    routes = {"/", "/automation", "/settings/integrations"}
    findings = audit._nav_link_findings(routes, {"/"}, {"/"})
    targets = {f.target for f in findings if f.check == "tela-sem-link"}
    assert targets == {"/automation", "/settings/integrations"}


def test_nav_link_findings_accepts_route_reached_by_link() -> None:
    routes = {"/", "/orders", "/orders/new"}
    findings = audit._nav_link_findings(routes, {"/"}, {"/orders"})
    assert findings == []


def test_frontend_routes_resolve_nested_relative_paths_and_pathless_layouts() -> None:
    source = """
      <Routes>
        <Route element={<PublicLayout />}>
          <Route path="/" element={<Home />} />
          <Route path="/produtos" element={<Catalog />} />
        </Route>
        <Route path="/app" element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="orders" element={<Orders />} />
          <Route path="orders/:codigo" element={<Detail />} />
          <Route
            path="finance"
            element={
              <PermissionRoute permissions={['finance.read']}>
                <Finance />
              </PermissionRoute>
            }
          />
        </Route>
        <Route path="/admin" element={<Layout />}>
          <Route path="users" element={<Users />} />
        </Route>
      </Routes>
    """
    assert audit._route_paths_from_source(source) == {
        "/",
        "/produtos",
        "/app",
        "/app/orders",
        "/app/orders/*",
        "/app/finance",
        "/admin",
        "/admin/users",
    }
