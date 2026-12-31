# PIX OPERATIONS RUNBOOK — GasFlow

**Data:** 2026-12-31
**Estado operacional:** integração PIX real **DESLIGADA**. Este runbook cobre
operação segura do estado atual (PIX estático + webhook com segredo) e prepara
a operação futura. **Nunca** executar procedimentos de dinheiro real sem Gate P
aprovado.

## 1. Verificação de estado (somente leitura)

- Confirmar `PAY_CORE_ENABLED=false` (default) no backend.
- Confirmar que nenhum adapter de PSP real está configurado/ativo.
- Confirmar `PSP_WEBHOOK_SECRET` definido apenas em variável de ambiente/cofre
  (nunca em repositório/log/chat).
- Confirmar que `GET /payments/pix` exige `finance.read` e mascara dados para
  não-admin.

## 2. Webhook PIX

**Sintomas comuns:**

| HTTP | Significado | Ação |
|---|---|---|
| 503 | `PSP_WEBHOOK_SECRET` ausente | Configurar segredo forte no ambiente; reiniciar o serviço conforme janela aprovada |
| 401 | Assinatura HMAC inválida | Verificar segredo no PSP e no backend; não desabilitar validação; investigar possível tentativa de forja |
| 413 | Corpo > 64 KiB | Verificar configuração do PSP; não aumentar limite sem análise |
| 400 | `event_id`/timestamp/valor/moeda/recebedor/tenant inválido ou divergente | **Não confirmar manualmente**; investigar divergência com o PSP e registrar incidente |
| 200 `duplicate: true` | `event_id` já processado | Esperado em retry; nenhuma ação |
| 200 `NOT_FOUND` | txid desconhecido | Verificar se é cobrança externa/estática ou atraso de criação; registrar |

**Rotação de segredo (quando houver PSP real e janela aprovada):** coordenar
com o PSP suporte a segredo duplo/transição; atualizar no ambiente; validar
webhook de teste assinado; revogar segredo antigo. Sem PSP real, não há rotação
externa a executar.

**Replay/divergência:** consultar `pix_webhook_events` por `event_id`/`txid`;
não editar status de pagamento diretamente no banco; usar auditoria e, se
necessário, procedimento formal de incidente.

## 3. Pagamentos e estornos

- Confirmação manual só é permitida por role com `finance.receive` e fica
  auditada; para PIX real, confirmação deve vir de liquidação comprovada do PSP.
- **Estorno PIX/PSP:** API retorna 409; não contornar via banco. Estorno real
  só com PSP homologado e confirmação do provedor.
- Estorno de meios manuais (ex.: dinheiro) é local e marcado
  `provider_status="LOCAL_REFUND"`.

## 4. Núcleo Rust (quando habilitado em homologação)

- Bind default `127.0.0.1:8091`; nunca expor via proxy público.
- `PAY_CORE_INTERNAL_TOKEN` obrigatório (fail-closed); token forte e rotacionável.
- `PAY_CORE_WEBHOOK_SECRET` vazio → webhook 503.
- Health: `GET /internal/v1/health`.
- Estado em memória: reinício perde pagamentos/inbox — **não usar em produção**
  até persistência durável.

## 5. Incidente de segurança

1. Não confirmar pagamentos suspeitos; preservar logs (sem expor segredos).
2. Rotacionar segredos comprometidos (`PSP_WEBHOOK_SECRET`,
   `PAY_CORE_INTERNAL_TOKEN`, credenciais do PSP quando existirem).
3. Registrar horário, `event_id`/txid, impacto e ações.
4. Acionar proprietário; avaliar notificação LGPD com apoio jurídico.
5. Não alterar produção/containers/banco sem autorização (Gate R).

## 6. O que NÃO fazer

- Não usar PIX real, chaves reais ou contas de produção em testes.
- Não acessar SPI/DICT diretamente.
- Não implementar wallet/saldo/transferência entre usuários.
- Não colar tokens/certificados/segredos no chat ou em documentos.
- Não abrir Gates A/B/C/M/R/S/P automaticamente.

## 7. Conferência PIX e plano dividido (operação manual)

1. Abra a Central Financeira → seção **Pagamentos** (web/Desktop).
2. Em **Fila de PIX pendentes**, confira no extrato bancário o valor, o nome
   observado, a conta de destino e a referência antes de confirmar.
3. O valor esperado é o da alocação PIX do plano (não o total do pedido quando
   há cartão/dinheiro restante).
4. Confirme somente após o crédito real; rejeite com motivo quando divergir.
5. Em **Plano de pagamento do pedido**, informe o código do pedido para ver
   total, recebido, saldo, modalidade e parcelas.
6. Cartão e dinheiro restantes só são baixados pelo fluxo autorizado
   (`POST /payments/allocations/{id}/settle`); PIX nunca é baixado por ali.
7. Se a API rejeitar a baixa por totais divergentes, pare e verifique
   pedido/plano/recebível; não tente compensar manualmente.
8. Para homologação local em PostgreSQL descartável, use
   `backend/scripts/homolog_payment_plans_pg.py` somente em banco de teste
   (`127.0.0.1`/homolog); nunca em produção.
9. O agente PIX do assistente apenas analisa e recomenda revisão humana; ele
   não confirma, não rejeita e não altera valores.
