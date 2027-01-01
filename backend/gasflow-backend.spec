import os

from PyInstaller.utils.hooks import collect_submodules

SRC = SPECPATH  # diretório backend/ (onde este spec vive)

hiddenimports = (
    collect_submodules("app")
    + collect_submodules("uvicorn")
    # Executados no boot do exe (desktop_entry.run_migrations):
    + collect_submodules("alembic")
    + collect_submodules("mako")
    # Fusos IANA: no Windows o zoneinfo depende do pacote tzdata (com os dados)
    + ["tzdata"]
)

# Alembic no exe: ini + migrations/ empacotados como datas, lidos em runtime
# por desktop_entry.run_migrations() a partir de <_MEIPASS>/migrations_bundle.
datas = [
    (os.path.join(SRC, "alembic.ini"), "migrations_bundle"),
    (os.path.join(SRC, "migrations"), "migrations_bundle/migrations"),
    # Espelhos de manifesto lidos em runtime pelos endpoints do desktop exe.
    (
        os.path.join(SRC, "app", "presentation", "api", "release_manifest.json"),
        "app/presentation/api",
    ),
    (
        os.path.join(SRC, "app", "presentation", "api", "mobile_version.json"),
        "app/presentation/api",
    ),
    (
        os.path.join(SRC, "app", "presentation", "api", "updates_store"),
        "app/presentation/api/updates_store",
    ),
]

a = Analysis(
    ["desktop_entry.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # ortools entra como dependência do backend web (Fase 8), mas fica FORA do
    # exe desktop: bundlá-lo arrasta protobuf/pandas (~200 MB) para um binário
    # que serve um PC único, e o import já é opcional no código — excluído aqui,
    # o otimizador cai na ordem original (comportamento documentado).
    excludes=["ortools"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="gasflow-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
)
