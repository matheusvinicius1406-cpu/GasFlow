# GASFLOW — Homologação Operacional

**Data:** 21/12/2026
**Commit de referência:** `77189a6` (CI em execução); última CI/D/E2E/Build verdes: `c80fda2`.

## Ambiente e evidenciado

| Ambiente | Estado | Evidência |
|---|---|---|
| Local (testes unitários/focados) | Verificado nesta rodada | 29 + 96 testes backend aprovados; ruff e mypy (401 arquivos) sem erros |
| CI (GitHub Actions) | Verde em `c80fda2` | CI `50820596978`, E2E `50820597049`, Build & Push `50820597073` = success |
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
| Recuperação de backup | Scripts e runbooks existem (`docs/architecture/BACKUP_RECOVERY.md`, `docs/operations/RUNBOOK.md`) | Restore real em ambiente isolado ainda não comprovado nesta missão |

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
