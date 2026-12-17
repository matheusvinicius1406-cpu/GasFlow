# 17 — ECA Digital (Lei 15.211/2025) — Avaliação de Aplicabilidade

**Data:** 2026-12-17
**Fontes consultadas em 2026-12-17:**
- Lei 15.211/2025 — https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2025/lei/l15211.htm
- Lei 15.352/2026 (vigência do ECA Digital a partir de 17/03/2026; ANPD como agência reguladora) — https://www.planalto.gov.br/ccivil_03/_Ato2023-2026/2026/Lei/L15352.htm
- Página ANPD ECA Digital — https://www.gov.br/anpd/pt-br/assuntos/eca-digital
- Notícia ANPD 09/12/2026: Guia de Mecanismos de Aferição de Idade e adaptação até **17/03/2027**; fiscalização a partir de 18/03/2027 — https://www.gov.br/anpd/pt-br/assuntos/noticias/anpd-publica-guia-sobre-mecanismos-de-afericao-de-idade-e-estende-prazo-para-plataformas-se-adaptarem-a-implantacao-dessas-solucoes
- Decreto 12.880/2026 (citado em fontes oficiais/DOU) — regulamenta o ECA Digital e atribui à ANPD a regulação/fiscalização da aferição de idade.

## 1. Descrição dos serviços

| Serviço | Público pretendido | Acesso | Publicidade/perfil |
|---|---|---|---|
| Painel de gestão (Web/Desktop) | Administradores, gestores, atendentes de revendas de gás | Autenticado + RBAC | Nenhuma |
| Driver PRO | Entregadores vinculados a uma revenda | Autenticado + QR/pairing | Nenhuma |
| Página pública de cadastro por convite (`/cadastro`) | Clientes adultos convidados por outros clientes | Link com token de convite | Nenhuma |
| Rastreio público (`/track/:token`) | Cliente que recebeu link do operador | Link opaco revogável | Nenhuma |
| Site institucional/formulários de lead (não presente neste repositório; APIs em `leads.py`) | Potenciais clientes B2B | Público | Nenhuma identificada no código |

## 2. Análise

- O **painel interno** e o **Driver PRO** não são produtos ou serviços
  disponibilizados ao público infantojuvenil; são ferramentas operacionais de
  uma revenda, com acesso controlado por funcionário/entregador contratado.
  **Conclusão: ECA Digital não se aplica a essas telas internas.**
- A **página de cadastro por convite** e o **rastreio público** são canais
  públicos. Embora não sejam dirigidos a crianças/adolescentes (o convite vem
  de cliente adulto e o rastreio acompanha entrega de gás), eles podem ser
  acessados por um adolescente que compartilhe o link. Não há coleta de dados
  de menores de forma direcionada, nem publicidade, nem perfilamento.
  **Conclusão preliminar: não há direcionamento a menores; não se exige
  aferição de idade nesses canais.** Porém, a avaliação exige revisão jurídica
  e monitoramento: se o site institucional ou novos canais forem voltados ao
  público geral com provável acesso de menores, o ECA Digital passa a exigir
  medidas adicionais.
- **Nenhum dado de criança/adolescente foi identificado como categoria
  específica nos modelos**; eventual dado de menor pode existir em cadastro de
  cliente (titular responsável) e deve seguir minimização e melhor interesse.

## 3. Medidas tomadas / não tomadas

| Item | Status |
|---|---|
| Aferição de idade | **Não implementada** — não exigida para os canais atuais conforme análise; não improvisar CPF/biometria/reconhecimento facial |
| Publicidade a menores | Não existe publicidade no sistema |
| Perfilamento de menores | Não existe |
| Supervisão parental | Não aplicável nesta análise |
| Informações para responsáveis | Não aplicável nesta análise; criar se houver canal para menores |
| Mecanismos de mitigação se vier a ser aplicável | Revisitar até 17/03/2027 (prazo de adaptação do Guia ANPD), monitorando atos posteriores da ANPD |

## 4. Pendências

1. Confirmar com o responsável se existe **site institucional público** (fora
   deste repositório) direcionado ao consumidor final e se há campanhas de
   marketing que possam atingir menores.
2. Se existir, fazer avaliação de risco específica e, se aplicável, adotar
   mecanismo de aferição de idade menos invasivo conforme o Guia ANPD.
3. Revisar esta análise antes de 17/03/2027 e após qualquer mudança de canal.
4. Revisão jurídica obrigatória.
