# Procedimento — Atendimento a Titulares (LGPD)

**Data:** 2026-12-17
**Estado:** procedimento interno; canal oficial `[PENDENTE DE CONFIRMAÇÃO PELO RESPONSÁVEL]`.

## 1. Recebimento

1. Registrar no protocolo interno: data/hora, nome do solicitante, forma de
   contato, tipo de pedido (acesso, correção, eliminação, etc.), descrição.
2. Gerar protocolo `DSR-AAAAMMDD-NNNN`.
3. Responder confirmando recebimento (quando o canal existir).

## 2. Verificação de identidade (proporcional)

- Não exigir documentos excessivos.
- Pedido feito pelo mesmo telefone/e-mail cadastrado: confirmação simples.
- Em dúvida razoável: um dado adicional já cadastrado (não pedir selfie,
  documento ou biometria por padrão).
- Nunca devolver dados de terceiros (ex.: dados de quem indicou o cliente).

## 3. Localizar o titular

| Tipo | Onde procurar |
|---|---|
| Cliente | `clients` por telefone/nome/código; pedidos; WhatsApp; entregas |
| Entregador | `delivery_drivers`, `driver_locations`, `driver_location_history`, `delivery_records` |
| Lead | `site_leads` por e-mail/telefone |
| Usuário do painel | `auth_users`, `auth_audit_log` |
| Contato WhatsApp | SQLite do serviço WhatsApp (`contacts`, `contact_preferences`) |

## 4. Atendimento

### Cliente
- **Acesso/portabilidade:** `POST /clients/{codigo}/export` (permissão
  `customer.write`) — devolve JSON com dados do titular; audita `LGPD_EXPORTED`.
- **Correção:** editar cadastro (`PUT /clients/{codigo}`) ou corrigir campos
  no CRM; registrar o que mudou.
- **Eliminação/anonimização:** `DELETE /clients/{codigo}/data` (permissão
  `customer.*`, admin/manager) — anonimiza PII, preserva pedidos/valores/fiscal;
  audita `LGPD_ERASED`. Idempotente.
- **Oposição a marketing:** ajustar preferência (`OPTED_OUT`/`SUPPRESSED`).

### Entregador / Lead / Usuário (manual nesta fase)
1. Exportar os registros do titular encontrados.
2. Para eliminação: corrigir/anonimizar manualmente os campos pessoais e
   registrar em `auth_audit_log` (sem copiar PII), preservando obrigações
   legais (ex.: comprovantes em controvérsia).
3. Avaliar com o jurídico antes de apagar dados financeiros/fiscais.

### Recusa parcial
Registrar o motivo jurídico (ex.: obrigação fiscal) na resposta ao titular.

## 5. Resposta e evidência

- Responder em linguagem clara no prazo legal aplicável (confirmar art. 19 e
  regulamentação).
- Arquivar: protocolo, data, decisão, campos alterados (contagens), quem
  executou. Não copiar PII desnecessária.
- Atualizar `docs/compliance/12-DIREITOS-TITULARES.md` se o fluxo mudar.

## 6. Quando escalar para o jurídico

- Dúvida sobre obrigação de manter dado após eliminação.
- Pedido envolvendo menor, dado sensível ou incidente.
- Pedido de autoridade pública.
- Recusa total/parcial.
