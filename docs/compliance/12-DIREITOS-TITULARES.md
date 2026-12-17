# 12 — Direitos dos Titulares

**Data:** 2026-12-17
**Base:** LGPD art. 18 e 19 (prazo e procedimento conforme regulamentação).

## 1. O que já funciona (com evidência)

| Direito | Cliente | Evidência |
|---|---|---|
| Confirmação de tratamento / acesso | Sim, via ficha do cliente no painel + export | `clients.py`, `Customer360` |
| Correção | Sim, edição do cadastro no painel | `UpdateClientUseCase` |
| Portabilidade | Sim, export JSON completo | `POST /clients/{codigo}/export`, `ExportClientDataUseCase`, `test_lgpd.py` |
| Anonimização/eliminação | Sim, com preservação fiscal | `DELETE /clients/{codigo}/data`, `EraseClientDataUseCase`, `test_lgpd.py` |
| Informação sobre compartilhamento | Parcial: canais documentados em `13`/`14`; sem endpoint automático | Documentação |
| Revogação de consentimento (marketing) | Via preferência `OPTED_OUT`/`SUPPRESSED`/`BLOCKED` no CRM/WhatsApp | `contact_preferences`, `whatsapp_automation/service.py` |
| Registro/protocolo | Auditoria `LGPD_EXPORTED` / `LGPD_ERASED` em `auth_audit_log` (sem PII) | `clients.py::_audit_lgpd` |

### 1.1 Implementado em 2026-12-17 — leads e entregadores

| Titular | Acesso/exportação | Anonimização | Endpoints (administrativos) |
|---|---|---|---|
| Lead do site (`site_leads`) | Sim, `ExportLeadDataUseCase` | Sim, `EraseLeadDataUseCase` (idempotente) | `GET /lgpd/leads/{id}/export`, `DELETE /lgpd/leads/{id}/data` |
| Entregador (`delivery_drivers`) | Sim, `ExportDriverDataUseCase` (sem hash de senha e sem PII de clientes das entregas) | Sim, `EraseDriverDataUseCase`: anonimiza cadastro, revoga sessões/refresh, remove localizações/histórico, invalida rastreio público; preserva entregas | `GET /lgpd/drivers/{codigo}/export`, `DELETE /lgpd/drivers/{codigo}/data` |

- Permissões: exportação exige `customer.write`; anonimização exige
  `customer.*`. Nenhum endpoint é público. Auditoria sem PII em
  `auth_audit_log`.
- Testes: `backend/tests/test_lgpd_extra.py` (7 testes).
- Usuários administrativos (`auth_users`) e contatos do WhatsApp continuam
  com atendimento manual documentado (remoção/anonimização exige avaliação
  do vínculo e de retenção legal).

**Limitações importantes:**
- O export/erase é executado por **operador autorizado** (permissão
  `customer.write` para export; `customer.*` para erase). Não existe portal
  self-service para o titular nem endpoint público de solicitação.
- **Entregadores, leads e usuários administrativos não têm caso de uso
  específico** de acesso/eliminação nesta fase. O atendimento é manual
  (ver procedimento).
- A recusa parcial (ex.: manter pedidos/pagamentos por obrigação fiscal) já
  segue o modelo de anonimização do cliente; registrar a justificativa
  jurídica na resposta.

## 2. Canal de atendimento

- Endereço de e-mail e telefone: **`[PENDENTE DE CONFIRMAÇÃO PELO RESPONSÁVEL]`**
  (não inventar; não publicar até confirmar).
- Enquanto não houver canal publicado, o procedimento interno
  `internal/procedimentos/atendimento-titular.md` define como receber e
  registrar pela equipe.

## 3. Fluxo mínimo (quando o canal existir)

1. Receber e registrar: data, nome, contato, tipo de pedido, descrição.
2. Gerar **protocolo** (ex.: `DSR-AAAAMMDD-0001`).
3. Verificar identidade de forma **proporcional** — não exigir documentos
   excessivos. Para pedido feito pelo mesmo telefone/e-mail cadastrado,
   confirmação simples; em dúvida razoável, um dado adicional.
4. Localizar o titular nos sistemas (cliente, entregador, lead, usuário).
5. Atender:
   - Cliente: export/erase pelos endpoints existentes (com autorização
     interna e auditoria).
   - Demais: procedimento manual (localizar registros, corrigir/anonimizar,
     registrar o que foi feito).
6. Responder no prazo legal aplicável (LGPD art. 19 e regulamentação) com
   linguagem clara.
7. Se houver recusa parcial, informar o motivo jurídico (ex.: obrigação
   fiscal).
8. Arquivar evidência do atendimento (sem copiar PII desnecessária).

## 4. Prazos e retenção legal

- Não apagar automaticamente o que precisa ser mantido por obrigação legal ou
  exercício regular de direitos (pedidos, pagamentos, recebíveis).
- Confirmar com o jurídico o prazo de resposta aplicável (art. 19 e
  regulamentação da ANPD).

## 5. Lacunas a implementar

- Portal/formulário público de solicitação + protocolo persistido (tabela
  própria) — **não implementado**; exige definir canal oficial e responsável.
- ~~Caso de uso de export/erase para entregador~~ — implementado (acima).
- ~~Caso de uso para lead~~ — implementado (acima).
- Caso de uso para **usuário administrativo** (`auth_*`): manter apenas
  desativação/anonimização manual com revisão jurídica (não apagar trilha de
auditoria).
- Contatos do serviço WhatsApp: procedimento manual espelhando
  `contact_preferences` e o cadastro no backend.
- Registro central de consentimentos e revogações (hoje espalhado entre
  `clients.marketing_status`, `contact_preferences` e auditoria do cadastro).
