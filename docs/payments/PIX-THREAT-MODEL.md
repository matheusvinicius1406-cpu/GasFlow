# PIX THREAT MODEL — GasFlow

**Data:** 2026-12-31
**Metodologia:** análise de ameaças sobre o fluxo PIX atual (Python) e o núcleo
Rust interno, baseada em código/testes locais. **Não** substitui pentest,
auditoria externa ou parecer LGPD. Nenhum dado real foi usado.

## 1. Ativos

- Status e valor de pagamentos/pedidos; lançamentos financeiros/recebíveis.
- Chave PIX, documento do titular, copy-paste/BR Code (PII/segredo operacional).
- `PSP_WEBHOOK_SECRET`, `PAY_CORE_INTERNAL_TOKEN`, credenciais de PSP (futuras).
- Trilha de auditoria e eventos de pagamento.
- Disponibilidade do webhook e do núcleo interno.

## 2. Fronteiras de confiança

| Fronteira | Entrada | Controle atual |
|---|---|---|
| Internet → webhook PIX | Corpo HTTP assinado | HMAC-SHA256, janela de timestamp, limite 64 KiB, parsing JSON estrito |
| Internet → API autenticada | JWT/sessão + RBAC | `finance.read/write/receive/refund`, admin para config PIX |
| Backend → núcleo Rust | HTTP interno `internal/v1` | Bind loopback/rede privada, `X-Internal-Token` em tempo constante, fail-closed |
| Núcleo → PSP (futuro) | API do PSP | **Não implementado**; exigirá mTLS/OAuth, segredo em cofre, allowlist |
| Operador/admin → config PIX | Chave/documento | Admin vê DTO completo; não-admin recebe DTO mascarado |

## 3. Ameaças e mitigações

| ID | Ameaça | Cenário | Mitigação atual | Residual |
|---|---|---|---|---|
| T01 | Webhook forjado | Atacante envia `CONFIRMED` sem segredo | 503 sem secret; 401 HMAC inválido; comparação em tempo constante | Segredo forte/rotação obrigatórios |
| T02 | Replay de webhook válido | Reenvio de evento legítimo | `event_id` obrigatório + inbox `pix_webhook_events` (unique) + status `PENDING` | Inbox em memória no Rust; DB no Python |
| T03 | Confirmação com valor divergente | Evento assinado com valor menor | `amount` obrigatório comparado com `payment.amount`; divergência → 400 sem confirmar | Sem consulta ativa ao PSP ainda |
| T04 | Confirmação cross-tenant/recipiente | txid de outro tenant/recebedor | Busca por txid + validação `tenant_id` e `recipient_key` contra pagamento | Colisão de txid entre tenants deve ser evitada na criação (txid determinístico por pedido) |
| T05 | Timestamp antigo / relógio | Reenvio tardio ou replay | `timestamp` unix inteiro, janela `PSP_WEBHOOK_MAX_AGE_SECONDS` (default 300s) | Sincronização NTP do host |
| T06 | Corpo gigante / DoS | Payload enorme no webhook ou API | Limite 64 KiB → 413; validações antes de persistir | Rate limit por IP dedicado não implementado no app (depende de proxy) |
| T07 | Divulgação de chave/documento | Usuário com `finance.read` vê PII | `to_public_dict()` mascara chave/documento e remove copy-paste para não-admin | Admin continua vendo por necessidade operacional; auditar acessos |
| T08 | Transição inválida | Cancelar confirmado, estornar pendente | Máquina de estados no service e no domínio Rust; 404/409 | Testes cobrem principais caminhos |
| T09 | Estorno PIX falso | Marcar `REFUNDED` sem PSP | API bloqueia PIX/PSP com 409; meio manual marca `LOCAL_REFUND`; Rust exige `provider_confirmed` | Estorno real só com PSP homologado |
| T10 | BR Code malformado | Payload com vírgula decimal, TLV inválido, CRC manipulado | Validador TLV/CRC/limites/ASCII + autoverificação; vetores compartilhados | Leitor bancário real não testado (sem PSP) |
| T11 | Injeção em campos | Nome/cidade/TXID com caracteres de controle/Unicode | Normalização ASCII, sanitização de TXID, rejeição de não-ASCII/controle | Revisar limites com PSP real |
| T12 | Valor definido pelo cliente | Cliente envia `amount` arbitrário em `POST /payments/` | **Pendência**: rota ainda aceita `amount`; financeiro FASE 8 valida recebível/overpay | Bloqueante de Gate P |
| T13 | Acesso ao núcleo Rust | Serviço exposto ou sem token | Default `127.0.0.1`, fail-closed sem token, token em tempo constante | Garantir firewall/rede interna no deploy futuro |
| T14 | Vazamento em logs | Chave PIX/txid/segredo em log | DTO mascarado; logs de auditoria; não logar segredo | Revisar logging do adapter real e do proxy |
| T15 | Dependências Rust | Crate vulnerável | Versões fixadas em `Cargo.lock`; sem auditoria CVE automatizada ainda (GFS-SEC-009) | Adicionar `cargo audit`/SCA no CI |
| T16 | Duplicidade/inconsistência financeira | `payments` vs `receivables` sem transação | Documentado; não migrar sem backup | Bloqueante para conciliação automática |

## 4. Riscos aceitos / desconhecidos

- **PSP real desconhecido**: modelo de ameaça do adapter real (mTLS, OAuth,
  rotação de segredo, IP allowlist, assinatura específica do provedor) não pode
  ser validado.
- **Conciliação**: não há garantia de que o webhook cobre todas as liquidações;
  PIX estático não identifica pagador.
- **LGPD**: base legal, retenção e direitos dos titulares para dados PIX não
  foram juridicamente avaliados.
- **Rust**: estado em memória, sem persistência durável/auditoria de produção;
  não homologado para produção.

## 5. Mitigações adicionadas (2026-12-31)

- **Divergência de total pedido/plano/recebível**: reconciliação transacional
  bloqueada após qualquer recebimento confirmado; baixa rejeita totais
  divergentes sem compensação silenciosa.
- **Atomicidade**: confirmação de alocação/PIX e criação de plano usam
  transação única com rollback total; testes injetam falhas no meio do fluxo e
  confirmam que ledger, pagamento, recebível, alocação e pedido voltam ao
  estado anterior.
- **Idempotência/concorrência**: chave `allocation:<id>` única no pagamento
  financeiro, `SELECT FOR UPDATE` na alocação (validado em PostgreSQL
  descartável), `verified_reference` NULL em declarações pendentes para
  permitir fila concorrente sem colisão.
- **Agente PIX**: allowlist somente leitura, sem ferramentas de confirmação,
  rejeição, baixa ou estorno; recomendação sempre `REVIEW_HUMAN`; prompt
  resistente a injeção e roteamento PIX prioritário.
- **Dados bancários**: fila/agente não expõem chave PIX ou conta de terceiros
  em notificação; confirmação continua humana e exige `finance.receive`.
- **Risco residual**: checkout/Mobile ainda não exibem a divisão; confirmação
  PIX via webhook PSP real continua fora do escopo.
