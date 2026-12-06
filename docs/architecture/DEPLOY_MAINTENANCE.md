# Deploy e Manutenção

## Produção (Home Server)

```bash
cp .env.production.example .env.production   # preencher
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
./scripts/smoke-test.sh
```

O backend aplica `alembic upgrade head` no boot. Referência completa:
[DEPLOY.md](../../DEPLOY.md).

## Ambientes

| Ambiente | Compose | Observação |
|---|---|---|
| Desenvolvimento | `docker-compose.yml` ou `./start-dev.sh` | SQLite opcional |
| E2E | `docker-compose.e2e.yml` | isolado |
| Homologação (Marcos Gás) | `docker-compose.homeserver*.yml` | cenário de validação |
| Produção | `docker-compose.prod.yml` | Home Server |

## Atualização

1. Backup (`backup-ssd.sh`).
2. `git pull` / nova imagem GHCR.
3. `docker compose ... up -d` (migrations no boot).
4. `smoke-test.sh` e `server-health.sh`.
5. Rollback: voltar a tag/imagem anterior e restaurar dump se a migration
   não for compatível.

## Checklist de deploy

- [ ] `.env` preenchido, segredos fora do Git
- [ ] `ENVIRONMENT=production` e chaves de serviço definidas
- [ ] migração com **um** head (`alembic heads`)
- [ ] backup recente
- [ ] smoke test verde
- [ ] `/health` 200 e `/metrics` acessível na rede interna
- [ ] login e um pedido de teste

## Manutenção preventiva

| Frequência | Tarefa |
|---|---|
| Diária | verificar backup e health |
| Semanal | revisar alertas e espaço em disco |
| Mensal | atualizar dependências com advisories (Trivy) |
| Por release | bump de versão em lockstep + CHANGELOG |

## Observações

- Não há deploy automatizado para produção no CI: `release.yml` publica
  artefatos, mas subir o servidor é ação do operador.
- Não fazer merge/push em `main` sem autorização (regra da missão e boa
  prática do projeto).
