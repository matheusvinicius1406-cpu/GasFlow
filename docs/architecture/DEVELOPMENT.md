# Procedimentos de Desenvolvimento

## Setup rápido

```bash
# Tudo de uma vez (Linux/macOS)
./start-dev.sh
# Windows
start-dev.cmd
```

Sobe backend, WhatsApp e frontend, com `admin / gasflow-dev` na primeira vez e
logs em `logs/`. `./stop-dev.sh` encerra.

### Manual

```bash
# Backend
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000

# Frontend
cd frontend && npm ci && npm run dev

# WhatsApp
cd whatsapp && npm ci && npm run build && npm run dev
```

## Convenções

- **Backend:** domínio sem framework; caso de uso em `application`; SQLAlchemy
  só em `infrastructure`; rota em `presentation/api`.
- **Frontend:** nova tela = nova feature em `src/features`, API em `lib/api`,
  UI reutilizando `components/ui` e tokens de `index.css`.
- **Commits:** conventional commits (`feat(escopo):`, `fix(escopo):`), pequenos
  e temáticos.
- **Migrations:** sempre nova revisão; um único head.
- **Flags:** mudança de risco entra atrás de flag com default seguro.

## Gates antes de PR

```bash
python -m ruff check . && python -m ruff format --check .
cd backend && python -m mypy app/ && python -m pytest -q
cd frontend && npm run build && npm test
cd whatsapp && npm run typecheck && npm test
cd desktop && npm run typecheck && npm test
```

## Documentação

- Toda mudança de arquitetura atualiza `docs/architecture/`.
- Todo módulo novo entra em `docs/functional/MODULES.md`.
- Decisões relevantes: registrar em `docs/STATUS_E_PLANO.md` ou ADR.
- Links relativos: validar com o checador descrito em
  [reports/C_DOCUMENTACAO.md](../reports/C_DOCUMENTACAO.md).

## Regras de ouro

1. Não quebrar contrato entre componentes sem versionar.
2. Não remover arquivos "antigos" sem provar que são mortos.
3. Não commitar segredos.
4. Não fazer operação Git destrutiva.
5. Preservar trabalho de outro agente/worktree.

## Onde pedir ajuda no próprio repo

| Assunto | Documento |
|---|---|
| Deploy | [DEPLOY.md](../../DEPLOY.md) |
| Status/pendências | [STATUS_E_PLANO.md](../STATUS_E_PLANO.md) |
| Home Server | [home-server/README.md](../home-server/README.md) |
| Mobile build | [mobile/android/BUILD.md](../../mobile/android/BUILD.md) |
| Segurança do repo | [security/repository-hygiene.md](../security/repository-hygiene.md) |
