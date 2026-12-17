# 01 — Matriz Legal

**Data de consulta:** 2026-12-17
**Método:** consulta às fontes oficiais indicadas no briefing; pontos
confirmados em 2026-12-17 estão marcados com ✅. O que não foi aberto e lido
integralmente está marcado como "conferir texto integral antes da publicação".

> Este documento **não** substitui parecer jurídico. Interpretações são
> propostas técnicas sujeitas a revisão por advogado.

## 1. Proteção de dados

| Norma | Artigo(s) / ponto | Fonte oficial | Consulta | Interpretação adotada | Funcionalidade afetada | Evidência |
|---|---|---|---|---|---|---|
| Lei 13.709/2018 (LGPD) | Art. 5º (definições), 6º (princípios), 7º (bases), 9º (transparência), 11 (dados sensíveis), 16 (retenção/eliminação), 18 (direitos), 37 (registro), 46 (segurança), 48 (incidentes) | planalto.gov.br `l13709compilado.htm` | 2026-12-17 (texto oficial citado; conferir integral antes da publicação) | Bases legais específicas por finalidade; minimização; segurança desde a arquitetura; atender direitos | Todo o sistema | `docs/compliance/03` a `15`; `backend/app/application/lgpd/use_cases.py` |
| Lei 15.352/2026 | Cria a Agência Nacional de Proteção de Dados (ANPD), altera LGPD e fixa vigência do ECA Digital | https://www.planalto.gov.br/ccivil_03/_Ato2023-2026/2026/Lei/L15352.htm | ✅ 2026-12-17 (Planalto, DOU 25/02/2026) | ANPD passa a ser agência reguladora; fiscalização do ECA Digital pela ANPD | Governança e incidentes | Barra lateral `docs/compliance/README.md`; `17-ECA-DIGITAL.md` |
| Resolução CD/ANPD 15/2024 | Art. 6º e 9º: comunicação à ANPD e titulares em **3 dias úteis**; registro por pelo menos **5 anos** | https://www.in.gov.br/web/dou/-/resolucao-cd/anpd-n-15-de-24-de-abril-de-2024-556243024 | ✅ 2026-12-17 (DOU 26/04/2024 e página da ANPD) | Só comunicar incidente confirmado com dados pessoais e risco/dano relevante; registrar todos os incidentes | Procedimento de resposta | `11-GESTAO-INCIDENTES.md` |
| Resolução CD/ANPD 2/2022 | Agentes de pequeno porte (alterações conferir na ANPD) | https://www.gov.br/anpd/pt-br/acesso-a-informacao/institucional/atos-normativos/regulamentacoes_anpd | Pendente leitura do texto atualizado | **Não presumir** regime simplificado pelo tamanho; verificar exclusões por alto risco (ex.: geolocalização de trabalhadores) | Encarregado/canal e adaptação simplificada | `13-FORNECEDORES-E-OPERADORES.md`; `15-AVALIACAO-RISCOS-RIPD.md` |
| Resolução CD/ANPD 18/2024 | Atuação do encarregado | mesma fonte ANPD | Pendente leitura | Não inventar encarregado; registrar pendência do responsável | Canais de contato | `public/*.md` (marcadores) |
| Resolução CD/ANPD 19/2024 | Transferência internacional de dados | mesma fonte ANPD | Pendente leitura integral | Toda API/terceiro no exterior precisa de hipótese e mecanismo | IA, mapas, fontes, relay, update | `14-TRANSFERENCIA-INTERNACIONAL.md` |
| Guias ANPD (cookies, legítimo interesse, segurança, RIPD) | Orientações | gov.br/anpd (links do briefing) | Pendente leitura | Aplicados como referência de boa prática | Cookies, IA, GPS | `08`, `15`, `16` |

## 2. Direito digital e consumidor

| Norma | Ponto relevante | Fonte | Consulta | Interpretação adotada | Evidência |
|---|---|---|---|---|---|
| Lei 12.965/2014 — Marco Civil da Internet | Art. 10 (guarda/uso de registros), art. 15 (prazo de guarda de registros de conexão por provedor de conexão) | planalto.gov.br | Pendente leitura integral | O GasFlow **não é provedor de conexão**; não aplicar automaticamente o prazo de 1 ano do art. 15. Guardar logs pelo tempo necessário (segurança/obrigação) e documentos fiscais pelo prazo legal próprio | `07-POLITICA-RETENCAO-DESCARTE.md` |
| Decreto 8.771/2016 | Regulamentação do Marco Civil | planalto.gov.br | Pendente | Requisitos de segurança e padrões | `09-POLITICA-SEGURANCA.md` |
| Lei 8.078/1990 — CDC | Art. 6º (informação), 25, 49 (arrependimento em contratação fora do estabelecimento, quando aplicável) | planalto.gov.br | Pendente | Termos devem refletir operação real, sem cláusula abusiva; não renunciar a direitos | `public/termos-de-uso.md` (rascunho) |
| Decreto 7.962/2013 | Comércio eletrônico: identificação do fornecedor, oferta, atendimento, cancelamento | planalto.gov.br | Pendente | Publicação depende de identidade real do fornecedor (pendente) | `public/termos-de-uso.md` |
| Lei 15.211/2025 — ECA Digital | Proteção de crianças e adolescentes em ambiente digital | https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2025/lei/l15211.htm | ✅ 2026-12-17 (vigência desde 17/03/2026; Lei 15.352/2026) | Painel interno não é dirigido a menores; avaliação do site público registrada | `17-ECA-DIGITAL.md` |
| Decreto 12.880/2026 | Regulamenta o ECA Digital; ANPD regula/fiscaliza aferição de idade | citado em fontes oficiais (DOU/ANPD) | ✅ informação indireta 2026-12-17 | Acompanhar cronograma oficial | `17-ECA-DIGITAL.md` |
| Guia ANPD de Aferição de Idade | Publicado em 09/12/2026; adaptação até **17/03/2027**; fiscalização a partir de 18/03/2027 | https://www.gov.br/anpd/pt-br/assuntos/noticias/anpd-publica-guia-sobre-mecanismos-de-afericao-de-idade-e-estende-prazo-para-plataformas-se-adaptarem-a-implantacao-dessas-solucoes | ✅ 2026-12-17 | Não implementar aferição de idade improvisada; só exigir se o serviço estiver abrangido | `17-ECA-DIGITAL.md` |

## 3. Outras áreas (quando aplicáveis)

| Área | Regra | Status |
|---|---|---|
| Código Civil | Contratos, responsabilidade civil | Revisão jurídica pendente |
| Tributário/fiscal | Guarda de documentos fiscais (ex.: ordem de serviço/registros comerciais) | **Não confirmado**; prazo de retenção de pedidos/pagamentos precisa de validação contábil |
| Trabalhista/previdenciário | Monitoramento de entregadores via GPS | Avaliação de desequilíbrio e base legal em `16-LEGITIMO-INTERESSE.md` e `15-AVALIACAO-RISCOS-RIPD.md`; revisão jurídica obrigatória |
| Contratação eletrônica | Decreto 7.962/2013 | Pendente identidade do fornecedor |

## 4. Questões abertas para advogado

1. Enquadramento da operação como agente de pequeno porte e possível exclusão
   por tratamento de alto risco (geolocalização de trabalhadores).
2. Base legal do rastreamento de entregadores: legítimo interesse x execução de
   contrato x consentimento livre (relação de trabalho pode mitigar a
   liberdade).
3. Prazo de retenção de pedidos, pagamentos, comprovantes e registros fiscais.
4. Transferência internacional para provedores de IA e mapas: cláusulas
   contratuais-padrão ou outro mecanismo da Res. 19/2024.
5. Aplicabilidade do ECA Digital aos canais públicos (cadastro por convite,
   rastreio público) — ver `17`.
6. Quem é controlador/operador em cada fluxo (ver `13`).
7. Texto final dos Termos de Uso e Política de Privacidade após preencher
   identidade jurídica e canais.
