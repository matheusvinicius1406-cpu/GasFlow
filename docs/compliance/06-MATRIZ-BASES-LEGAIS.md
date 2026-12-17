# 06 — Matriz de Bases Legais

**Data:** 2026-12-17
**Aviso:** proposta técnica; **toda linha exige revisão jurídica** antes de ser
tratada como definitiva.

| Finalidade | Dados | Base proposta | Por que não usar outra | Salvaguardas / observações |
|---|---|---|---|---|
| Cadastro, pedido, entrega e atendimento | nome, telefone, endereço, itens, valores | **Execução de contrato** (art. 7º, V) | Consentimento não é necessário para dado essencial ao contrato; evitar consentimento artificial | Aviso de privacidade informativo; minimização; o cadastro público agora declara ciência do aviso, não "autorizo" genérico |
| Emissão de documento/registro fiscal e financeiro | pedido, pagamento, valores, `holder_document` quando aplicável | **Obrigação legal/regulatória** (art. 7º, II) | — | Confirmar com contabilidade quais campos são exigidos; reter pelo prazo fiscal |
| Prova de entrega | foto, assinatura, endereço, eventual coordenada | **Execução de contrato** ou **exercício regular de direitos** (art. 7º, VI) | Evitar consentimento para prova operacional | Anonimização de cliente preserva binário para defesa em controvérsia (decisão registrada em `lgpd/use_cases.py`) |
| Segurança, prevenção a fraude, auditoria | IP, user agent, logs, auditoria | **Legítimo interesse** (art. 7º, IX) ou obrigação legal quando aplicável | Não usar consentimento para log de segurança | Teste de balanceamento em `16`; minimizar campos; prazo de retenção a definir |
| Marketing, reativação, campanhas | telefone, nome, preferência | **Consentimento** (art. 7º, I) quando o contato não é cliente ativo; **legítimo interesse** apenas com opt-out e avaliação para clientes com relação prévia | Não usar consentimento genérico do cadastro para marketing | Preferência `OPTED_IN/OPTED_OUT/SUPPRESSED/BLOCKED`; opt-out via WhatsApp/canal; campanhas exigem `WA_BROADCAST_ENABLED=true` |
| Rastreamento de entregadores | GPS, horário, velocidade | **Execução de contrato / legítimo interesse** — **em avaliação** (relação de trabalho pode afetar liberdade do consentimento) | Consentimento pode não ser livre em relação de emprego | Janela de trabalho obrigatória; sem `ACCESS_BACKGROUND_LOCATION`; serviço visível com notificação; retenção 90 dias; aceite **ou** recusa sem bloquear o app; só inicia com aceite válido; RIPD recomendado (`15`) |
| Leads do site | e-mail, nome, telefone, mensagem | **Consentimento** ou **legítimo interesse** — **definir** | — | Falta aviso de privacidade no formulário (lacuna registrada) |
| Uso de IA para atendimento/operação | texto, metadados | **Execução de contrato** (atendimento) ou **legítimo interesse** com salvaguardas | Evitar enviar conversa inteira | `AIPrivacyGuard`; provedores gratuitos com retenção própria (verificar termos); não usar para treinar sem transparência |
| Geocoding de endereços | endereço/CEP | **Execução de contrato** | — | Envio a terceiros (OSM etc.) informado na política; avaliar auto-hospedagem |
| Compartilhamento com operadores (WhatsApp, hospedagem, IA) | conforme fluxo | Mesma base da finalidade principal | — | Contrato/instruções do controlador; inventário em `13` |

## Dados sensíveis (art. 11)

Nenhum dado sensível (saúde, biometria, raça, religião, política etc.) foi
identificado nas tabelas atuais. **Atenção:** comprovantes podem conter
imagem de ambiente doméstico; `delivery_drivers.document` e
`payment_methods.holder_document` são dados financeiros/identificadores, não
sensíveis, mas de alto risco e sujeitos a minimização. Qualquer introdução de
biometria/reconhecimento facial exige base do art. 11 e RIPD.

## Reutilização incompatível

- Não usar dados coletados para entrega em campanhas de marketing sem base
  específica e informação.
- Não usar conversas do WhatsApp para treinamento de modelo de IA externo sem
  fundamento e transparência.
- Não usar dados de rastreamento para avaliação de desempenho com decisão
  exclusivamente automatizada sem avaliação específica e direito de revisão.
