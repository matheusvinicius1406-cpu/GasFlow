# 20 — Termos e Documentos: Estrutura e Regras

**Data:** 2026-12-17

## 1. Documentos criados (rascunhos)

### Públicos (em `public/` — NÃO publicados)
| Documento | Público-alvo | Estado |
|---|---|---|
| `politica-de-privacidade.md` | Todos (site, app, painel) | Rascunho com marcadores |
| `politica-de-cookies.md` | Visitantes/usuários web | Rascunho com marcadores |
| `termos-de-uso.md` | Consumidores/clientes (contratação eletrônica) | Rascunho com marcadores |
| `aviso-privacidade-clientes.md` | Clientes | Rascunho |
| `aviso-privacidade-driver.md` | Entregadores (Driver PRO) | Rascunho |

### Internos
Políticas, procedimentos, matrizes e modelos listados no `00-INDICE-GERAL.md`.

## 2. Separação obrigatória de documentos

| Documento | Não misturar com |
|---|---|
| Termos do consumidor (CDC/Decreto 7.962) | Termos de uso interno, regras de entregador, política de privacidade |
| Regras de uso interno (admin/gestor/atendente) | Termos do consumidor; não é renúncia a direitos trabalhistas |
| Regras do entregador | Termos do consumidor; avaliar com advogado trabalhista |
| Política de Privacidade | Termos de Uso; não usar "aceitação de termos" como base para todo tratamento |
| Política de Cookies | Política de Privacidade (referência cruzada, conteúdo próprio) |
| Contrato com fornecedor/DPA | Documentos públicos |

## 3. Regras de redação

- Não incluir cláusula abusiva, renúncia a direitos legais ou exclusão de
  responsabilidade por falha de segurança/vazamento/tratamento ilícito.
- Não afirmar que "usar o app significa aceitar todo e qualquer tratamento".
- Não inventar preços, prazos, taxas, endereço, canais, CNPJ ou condições
  comerciais. Usar `[PENDENTE DE CONFIRMAÇÃO PELO RESPONSÁVEL]` até confirmar.
- Informar finalidades, dados, compartilhamentos, retenção, direitos e canal.
- Termos do consumidor devem refletir a operação real (produtos GÁS/ÁGUA,
  entrega, pagamento PIX/dinheiro/cartão, cancelamento, arrependimento quando
  aplicável — confirmar regra comercial atual antes de publicar).
- Aviso do Driver deve descrever corretamente: GPS em primeiro plano com
  notificação visível, somente dentro da janela de trabalho, não inicia
  sozinho, retenção de 90 dias, quem acessa, como recusar, como exercer
  direitos.

## 4. Versionamento e prova

- Cada documento público terá `Versão` e `Data de vigência`.
- Mudança de texto que altere tratamento/consentimento exige bump de versão e
  novo registro (ex.: `PRIVACY_NOTICE_VERSION` no cadastro público; `1.0` na
  tela de consentimento do Driver PRO).
- Guardar histórico de versões (Git + registro interno).

## 5. Gate de publicação (obrigatório antes de ir ao ar)

1. Preencher todos os marcadores `[PENDENTE...]`: razão social/CPF/CNPJ,
   endereço, e-mail/telefone de contato/privacidade, encarregado (ou
   justificativa de dispensa), representante legal.
2. Confirmar base legal por finalidade com advogado.
3. Revisar Termos com foco em CDC/Decreto 7.962/2013.
4. Aprovar por representante legal.
5. Registrar versão e data.
6. Só então adicionar links no frontend/backend e remover o aviso de rascunho.
