# Plano — colunas Float legadas → Numeric (passo seguinte, NÃO executado)

Estado em 19/12/2026 (Onda 2, frente B, empilhada no PR #107):

- Já são `Numeric(10,2)`: `orders` (subtotal/delivery_fee/discount/total),
  `order_items` (unit_price/subtotal) e o financeiro FASE 8
  (`financial_models`: payments/receivables/expenses/cash/ledger/budget/
  cash_sessions).
- Ainda são `Float`: `products.preco`, `products.preco_cartao_1x/2x`
  (`product_model.py`), `payment_methods.fee_value/discount_value` e
  `payments.amount` do serviço de pagamento (`payment_model.py`), e o preço
  por segmento (`ProductSegmentPriceModel.preco`, em `client_model.py`).

Nesta onda o cálculo interno virou Decimal (`app/domain/money.py`) e o float
restante nessas colunas é só forma de armazenamento: a escrita converte no
repositório e a leitura volta por `money()`/`rate()` (float via `str`, nunca
binário). Trocar o tipo da coluna é migration de banco e **não** foi feita
aqui — sem acesso ao banco real, sem backup conferido e sem janela de
deploy definida, seria exatamente o tipo de mudança silenciosa que a
revisão da Onda 1 vetou.

## Como executar quando houver janela (reversível)

1. **Backup antes**: dump completo (Postgres: `pg_dump`; SQLite: cópia do
   arquivo com o serviço parado) + restore testado em ambiente separado.
   Sem restore testado, não migrar.
2. **Inventário de valores**: por coluna, contar linhas, `min/max`, nulos e
   valores com mais de 2 casas decimais (fee/discount percentual pode ter
   3+ casas legítimas — essas colunas viram `Numeric(12,6)`, não `(10,2)`;
   preço/amount viram `Numeric(10,2)`).
3. **Comparação de totais antes**: registrar, por tenant, `SUM` quantizado
   em centavos de cada coluna monetária e contagem de linhas. É a foto que
   o passo 5 confere.
4. **Migration aditiva e reversível** (Alembic): `ALTER TABLE ... ALTER
   COLUMN ... TYPE NUMERIC(10,2) USING ROUND(coluna::numeric, 2)` no
   Postgres; no SQLite, recriar tabela (batch mode do Alembic) copiando os
   dados. Uma coluna por migration, para rollback granular. Atualizar os
   models SQLAlchemy (`Float` → `Numeric`) no mesmo PR da migration e
   remover as conversões `float(...)` de escrita nos repositórios
   (`product_repository`, `payment_repository`, `crm_extras_repository`).
5. **Comparação depois**: repetir o passo 3 e exigir igualdade centavo a
   centavo por tenant; divergência = rollback, não "ajuste".
6. **Rollback**: migration reversa volta a coluna para `Float`/`DOUBLE
   PRECISION` (valores em centavos sobrevivem exatos o bastante para o
   contrato numérico) ou restore do backup do passo 1, se a comparação do
   passo 5 falhar. O código Decimal desta onda funciona com os dois tipos
   de coluna, então rollback de schema não exige rollback de código.
7. **Validação**: rodar a suíte monetária
   (`backend/tests/test_money_decimal_internal.py`, inclui roundtrip de
   persistência) e conferir dashboard/pagamentos em homologação antes de
   produção.

## Fora deste plano

- Percentuais em relatórios (`_pct_change`, `_pct_share`, trend do
  dashboard) continuam saindo como número JSON de 1 casa — são indicador,
  não dinheiro; o cálculo já é Decimal.
- Coordenadas, scores e durações seguem float: não são valores monetários.
