# Manual do Operador — GasFlow

Guia do dia a dia para quem administra o GasFlow. Para instalação e deploy, ver
[DEPLOY.md](../../DEPLOY.md); para recuperação de servidor, ver
[BACKUP_RECOVERY.md](../architecture/BACKUP_RECOVERY.md).

## 1. Abrir a operação

1. Confirme que o Home Server está ligado e o painel abre.
2. Verifique o status do WhatsApp (conectado) em **WhatsApp**.
3. Abra a sessão de caixa em **Financeiro**.
4. Confira o painel: pedidos pendentes, entregas do dia, estoque abaixo do mínimo.

## 2. Encerrar a operação

1. Feche as entregas em aberto ou reprograme.
2. Confira recebimentos e feche a sessão de caixa.
3. Verifique se há automações/campanhas ainda em fila.
4. Registre ocorrências do dia.

## 3. Usuários e permissões

**Admin → Usuários.** Papéis:

| Papel | Uso |
|---|---|
| ADMIN | acesso total, gerencia usuários |
| MANAGER | operação completa, sem administração de sistema |
| OPERATOR | pedidos, clientes, financeiro do dia, WhatsApp |
| DRIVER | apenas entregas atribuídas (app) |

Regra: menor privilégio. Não compartilhe login; crie um usuário por pessoa.
Toda ação administrativa fica em **Admin → Auditoria**.

## 4. Produtos

**Produtos → Novo.** Informe código único, tipo (GÁS/ÁGUA), preço e estoque
inicial. Produto sem estoque não deve ser ofertado.

## 5. Estoque

**Estoque.** Registre entradas, ajustes e acompanhe mínimos. O sistema cria
snapshot diário automático. Ajuste manual exige justificativa e fica auditado.

## 6. Pedidos

**Pedidos → Novo** ou receba pelo WhatsApp. Fluxo:
`PENDENTE → CONFIRMADO → PREPARANDO → EM ENTREGA → ENTREGUE`.
Cancelamento exige motivo; confirme a reversão de estoque.

## 7. Entregas

**Entregas.** Atribua ao entregador (ou use a sugestão de despacho). O
entregador usa o **Driver PRO**. Acompanhe no mapa. Ao concluir, confira o
comprovante.

## 8. Entregadores

**Entregadores.** Cadastre, gere a credencial do app e pareie o celular por QR.
Revogue o acesso imediatamente em caso de desligamento.

## 9. Caixa e financeiro

- Abertura com valor inicial.
- Registre sangria/suprimento com motivo.
- Receba por PIX/dinheiro/cartão conforme cadastro.
- Feche o caixa conferindo o sistema com o físico.
- Estornos exigem permissão de gestor.

## 10. Indicadores

**Dashboard** e **Financeiro**: pedidos, faturamento, ticket médio, entregas,
tempo, estoque crítico, clientes inativos. Exporte relatório quando precisar.

## 11. Atendimento e WhatsApp

- Conecte em **WhatsApp → Contas** (QR) ou pela Cloud API oficial.
- Sincronize contatos para o CRM.
- Respeite o consentimento: quem pediu para sair não recebe campanha.
- Use listas/segmentos para campanhas; acompanhe resultados.
- Em caso de bloqueio (429), aguarde o `Retry-After`; não force envio.

## 12. Integrações

**Configurações → Integrações.** Configure sites de revenda e importação.
Verifique os logs de sincronização antes de abrir chamado.

## 13. Resolver falhas comuns

| Sintoma | Verificação | Ação |
|---|---|---|
| Painel não abre | servidor ligado, containers | reiniciar stack; ver logs |
| WhatsApp desconectado | tela de contas | reconectar QR |
| Entregador sem rota | atribuição do dia | atribuir/despachar |
| App não atualiza | `/mobile/version` | conferir Release e `mobile_version.json` |
| Impressão falha | agente no Windows | reiniciar agente |
| Caixa divergente | movimentos do turno | conferir lançamentos antes de fechar |

## 14. Recuperação do servidor

1. Pare a stack.
2. Restaure o backup mais recente (`pg_restore` / scripts em `deploy/home-server`).
3. Suba a stack; o boot aplica migrations.
4. Valide `server-health.sh`, login e um pedido de teste.
5. Comunique o ocorrido e registre.

## 15. O que **não** fazer

- Não compartilhar senhas ou chaves de serviço.
- Não editar o banco manualmente sem backup.
- Não publicar em produção fora do processo.
- Não usar o WhatsApp para contatos sem consentimento.
