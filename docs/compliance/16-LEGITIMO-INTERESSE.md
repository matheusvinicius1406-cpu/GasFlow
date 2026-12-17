# 16 — Avaliação de Legítimo Interesse (LIA)

**Data:** 2026-12-17
**Base:** LGPD art. 7º, IX e art. 10; Guia ANPD de Legítimo Interesse.
**Aviso:** proposta técnica — revisão jurídica obrigatória. O legítimo
interesse **não** é autorização genérica.

## 1. Rastreamento de entregadores — avaliação preliminar

| Etapa | Análise |
|---|---|
| Finalidade | Acompanhar a rota e confirmar a entrega ao cliente; segurança da operação. |
| Necessidade | A última posição pode ser suficiente para o mapa em tempo real; o **histórico** de 90 dias precisa de justificativa específica (prova de entrega, auditoria de rota). Avaliar reduzir frequência/precisão. |
| Expectativa legítima | O entregador sabe que usa app de rota e vê notificação persistente; a tela de consentimento informa o quê/quando/retenção/quem vê. |
| Impacto | Monitoramento de trabalhador pode gerar pressão, controle de ritmo e vigilância fora do necessário. Relação de trabalho pode mitigar a liberdade do consentimento. |
| Balanceamento | Interesse da operação é legítimo, mas o impacto é alto. Salvaguardas: janela de trabalho, sem localização em background, prazo de 90 dias, acesso por função, recusa livre sem bloqueio do app, sem decisão automatizada punitiva. |
| Direito de oposição | O entregador pode recusar o rastreamento e continuar usando o app (implementado nesta missão). |
| Conclusão preliminar | **Sustentável apenas com salvaguardas e RIPD**; definir com jurídico se a base é execução de contrato (art. 7º, V) ou legítimo interesse (art. 7º, IX), considerando a relação trabalhista. |

## 2. Segurança, logs e auditoria

| Etapa | Análise |
|---|---|
| Finalidade | Prevenir fraude, investigar incidentes, garantir integridade. |
| Necessidade | IP, user agent, rota, status, ações administrativas. **Minimizar**: não copiar payloads completos/PII em auditoria. |
| Expectativa | Usuários esperam controles de segurança e trilha de auditoria. |
| Impacto | Baixo a médio (IP é dado pessoal; `before/after` pode conter PII). |
| Balanceamento | Interesse forte; manter retenção curta para logs e higienizar auditoria. |
| Conclusão | Legítimo interesse plausível; definir prazos e higienizar `before_json`/`after_json` (ação S5). |

## 3. Reativação/recompra de clientes

| Etapa | Análise |
|---|---|
| Finalidade | Reativar clientes inativos (gás/água é compra recorrente). |
| Necessidade | Nome, telefone, histórico de compra e endereço. |
| Expectativa | Cliente que compra regularmente pode esperar contato; porém marketing exige **opt-out claro**. |
| Impacto | Baixo/Médio (incomodidade, exposição de preferência). |
| Balanceamento | Reativar apenas clientes com relação prévia; respeitar `OPTED_OUT/SUPPRESSED/BLOCKED`; mensagens com identificação e opção de parar; quiet hours e limites anti-ban. |
| Conclusão | Aceitável com opt-out funcional e registro de preferência; **não** usar para contatos sem relação. Primeiro contato/lead exige consentimento. |

## 4. Geocoding e melhoria de rota

- Envio de endereço a APIs públicas de mapas: necessário à execução do
  contrato (entrega); não é legítimo interesse autônomo.
- Avaliar auto-hospedagem para reduzir compartilhamento.

## 5. Registro exigido

Para cada uso de legítimo interesse, manter: finalidade, necessidade,
expectativa, impacto, balanceamento, salvaguardas, direito de oposição e data
da avaliação. Este documento é o registro inicial; cada alteração de
funcionalidade exige reavaliação.
