# PIX PROVIDER COMPARISON — GasFlow

**Data:** 2026-12-31
**Status:** comparação **bloqueada por falta de dados**. Nenhum PSP foi
contratado, integrado, testado em sandbox ou recomendado para uso pago.

## 1. Regra de custo e prioridade

- Política: sem plataforma paga automática, sem serviço pago obrigatório, sem
  fallback pago automático e sem tarifa desconhecida. Nenhum custo pode ser
  assumido sem aprovação explícita do proprietário.
- API "gratuita" **não** significa transação gratuita: tarifas por transação,
  mensalidade, antecipação, estorno, consulta e integração precisam ser
  confirmadas por escrito.
- Prioridade: **instituição que já recebe os pagamentos da distribuidora**, se
  possuir API PIX adequada (cobrança dinâmica, webhook, consulta, estorno,
  conciliação). A instituição atual **não foi identificada** nesta missão e não
  foram solicitados tokens, certificados ou credenciais no chat.

## 2. O que existe no código hoje

| Nome no código | Implementação real | Situação |
|---|---|---|
| `mock` (`MockPixProvider`) | Em memória, sem rede | Somente testes sintéticos |
| `http` (`HttpPixProvider`) | Contrato genérico `/pix` e `/pix/{txid}` | **Não homologado**; não corresponde a nenhum PSP identificado |
| `gerencianet`, `pagseguro`, `mercadopago` | Aliases para o mesmo `HttpPixProvider` genérico | **Não são integrações reais**; não usar |
| PIX estático (`static_brcode`) | BR Code local no backend | Cobrança assistida; sem conciliação automática |

## 3. Critérios de avaliação (a preencher com dados oficiais)

| Critério | Instituição atual da distribuidora | Provedor A | Provedor B |
|---|---|---|---|
| Identificação/contrato/CNPJ | **Desconhecido** | — | — |
| API PIX dinâmica (cobrança) | Desconhecido | — | — |
| Webhook oficial + validação de assinatura | Desconhecido | — | — |
| Consulta de cobrança/liquidação | Desconhecido | — | — |
| Estorno/devolução | Desconhecido | — | — |
| Autenticação (mTLS/OAuth/certificado) | Desconhecido | — | — |
| Sandbox/homologação | Desconhecido | — | — |
| Tarifa por transação | **Desconhecido — não presumir grátis** | — | — |
| Mensalidade/setup | Desconhecido | — | — |
| Tarifa de estorno/consulta | Desconhecido | — | — |
| SLA/disponibilidade | Desconhecido | — | — |
| Suporte e documentação versionada | Desconhecido | — | — |
| Dados/DPA/LGPD e região | Desconhecido | — | — |
| Conciliação/relatórios | Desconhecido | — | — |

## 4. Decisão

- **Nenhum provedor selecionado.**
- Manter `MockPixProvider` e o HTTP genérico **desligados** para qualquer
  operação real; não mapear aliases de marca para contrato genérico.
- Próximo passo depende do proprietário informar qual instituição já recebe os
  PIX da distribuidora e fornecer documentação oficial/contrato de custos fora
  do chat (nunca tokens/certificados em conversa).
- Somente após contrato real: implementar adapter dedicado, validar sandbox,
  registrar custos aprovados e submeter ao Gate P.
