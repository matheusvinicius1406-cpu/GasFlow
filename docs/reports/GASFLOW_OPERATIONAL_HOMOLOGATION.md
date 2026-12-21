# GASFLOW — Homologação Operacional

**Data:** 21/12/2026 (ciclo 3)
**Commit de referência:** `731b89d` — CI (`50859686400`, inclui Trivy e Migrations PostgreSQL com backfill), E2E (`50859686584`) e Build (`50859686237`) verdes.

## Ambiente e evidenciado

| Ambiente | Estado | Evidência |
|---|---|---|
| Local (testes unitários/focados) | Verificado nesta rodada | 86 + 104 + 68 + 170 + 80 testes backend aprovados em execuções focadas (rate limit, cifra/auth_config, integrações, migrations SQLite, público/auth, stack/deploy, estoque/financeiro/relatórios/IA, WhatsApp/backup/desktop); ruff e mypy (402 arquivos) sem erros |
| CI (GitHub Actions) | Verde em `731b89d` | CI `50859686400` (Trivy + Migrations PostgreSQL com backfill de dados legados), E2E `50859686584`, Build & Push `50859686237` = success |
| Ambiente isolado E2E local (`docker-compose.e2e.yml`) | Não executado nesta rodada | Não subir builds pesados simultâneos à stack operacional no Home Server; previsto em janela dedicada |
| Staging | Não existe separado | Ambiente isolado/E2E é a única pré-produção |
| Dispositivo físico (Galaxy S10 SM-G973F, Android 12) | Bloqueado | `adb devices` sem dispositivos conectados |
| Produção | Operacional, sem deploy desta rodada | 6 containers healthy; URL pública `https://gasflow-server.shares.zrok.io` |

## Fluxos e critérios

| Fluxo | Estado | Observação |
|---|---|---|
| Cliente acessa `/`, `/produtos`, `/pedir`, `/acompanhar`, `/atendimento` | Implementado e coberto por testes/CI | Rotas públicas da Sprint 2.2 |
| Criação de pedido público com idempotência e concorrência | Implementado e testado | Testes de backend cobrem replay, conflito, colisão e rollback |
| Pedido chega ao painel interno | Implementado; depende de login interno | Login do admin bloqueado por dados (`AMBIGUOUS_MEMBERSHIP`) |
| Estoque, entrega, financeiro, relatórios de ponta a ponta com dados controlados | Pendente de homologação operacional | Requer login admin e janela autorizada |
| Driver offline/online, GPS, comprovantes | Implementado e testado em CI | Homologação física pendente de dispositivo |
| WhatsApp Baileys (QR, reconexão, envio/recebimento) | Container operacional healthy | Teste real controlado pendente de autorização/credenciais |
| Recuperação de backup | Scripts e runbooks existem (`docs/architecture/BACKUP_RECOVERY.md`, `docs/operations/RUNBOOK.md`) | Testes automatizados de backup/restore em `test_ops01d_backup_restore.py` (80 testes focados aprovados); restore real em ambiente isolado ainda não comprovado nesta missão |
| Criptografia de credenciais de integração | Implementado e testado | AES-256-GCM em `auth_config`, chave fora do Git (`INTEGRATION_AUTH_CONFIG_KEY`), rotação e backfill validados em SQLite/PostgreSQL; deploy da migration pendente de autorização |

## Roteiro controlado para homologação (quando autorizado)

1. Criar cliente de teste identificado como homologação (sem misturar com vendas reais).
2. Confirmar produto real no catálogo (sem inventar preço/cadastro).
3. Criar pedido público controlado e confirmar código/status.
4. Autenticar no painel e localizar o pedido.
5. Validar estoque e movimentação.
6. Atribuir entregador de teste.
7. Receber no Driver, atualizar status e localização.
8. Registrar comprovante e concluir.
9. Conferir lançamento financeiro e relatório.
10. Conferir auditoria e LGPD.

Não enviar mensagens reais em massa nem registrar pagamentos reais sem autorização específica.
