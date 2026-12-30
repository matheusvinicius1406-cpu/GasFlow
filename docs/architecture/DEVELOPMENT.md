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

## Assinatura de commits (SSH)

A partir de 2026-12-30 o checkout oficial em `main` assina commits com uma
chave SSH **exclusiva para assinatura Git** (`commit.gpgsign=true`,
`gpg.format=ssh`). Ela é separada das chaves de aplicativo (assinatura do
GasFlow Server, keystore Android e certificados de atualização); nunca reutilize
uma chave de aplicativo para assinar commits.

- **Chave privada:** `~/.ssh/id_ed25519_gasflow_signing` (fora do repositório;
  nunca commitar nem colar em issues/relatórios).
- **Chave pública:** cadastrada na conta GitHub como *Signing Key* com o título
  `GasFlow commit signing 2026-12-30`.
- **Allowed signers local:** `~/.ssh/gasflow_allowed_signers`, usado por
  `gpg.ssh.allowedSignersFile` para verificação local.

Configuração local do clone (não é global da máquina):

```bash
git config --local gpg.format ssh
git config --local user.signingkey ~/.ssh/id_ed25519_gasflow_signing.pub
git config --local commit.gpgsign true
git config --local gpg.ssh.allowedSignersFile ~/.ssh/gasflow_allowed_signers
```

Em outro clone ou máquina, copie a chave privada com permissão `600`, crie o
`allowed_signers` com o e-mail e a chave pública, rode os comandos acima e
cadastre a chave pública no GitHub. Para conferir:

```bash
git log --show-signature -1   # deve mostrar "Good \"git\" signature"
git cat-file commit HEAD | grep -A2 '^gpgsig'
```

O GitHub só mostra o selo *Verified* depois que a chave pública está cadastrada
como Signing Key na conta. A exigência de commits assinados na proteção da
`main` **não** foi ativada: primeiro é preciso confirmar que o processo funciona
para o proprietário e para commits de automação (Dependabot). Se a chave for
perdida, gere outra (`ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519_gasflow_signing`),
adicione a pública ao GitHub e atualize `user.signingkey`/`allowedSignersFile`.
Não reescreva commits antigos para assiná-los.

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
