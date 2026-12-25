# ADR-0002 — Site e Vendas Online vs. Configurações → Integrações → Site GasFlow

- **Data:** 2026-12-25 (America/Belém, UTC-3)
- **Status:** Aceito
- **Onda:** 5

## Contexto

O site público (`/`, `/produtos`, `/pedir`, `/acompanhar`, `/atendimento`) é
servido pelo mesmo backend FastAPI e já possui APIs públicas de catálogo,
configuração comercial, pedidos, contato e rastreio. O painel administrativo
anterior concentrava o controle comercial em "Configurações comerciais" e as
integrações de revenda em "Configurações → Integrações", sem um módulo
operacional dedicado ao site e sem uma tela técnica de integração do Site
GasFlow.

## Decisão

1. **Módulo de primeiro nível "Site e Vendas Online"** (`/app/site`) concentra
   as funções operacionais e de negócio: visão do catálogo público real,
   pedidos com origem `WEB`, status de prontidão da venda online, versão do
   catálogo e reprocessamento idempotente da versão pública.
2. **"Configurações → Integrações → Site GasFlow"**
   (`/app/settings/integrations/site`) concentra somente a configuração
   técnica: URL pública, estado habilitado, teste de conexão contra o contrato
   do catálogo público e últimos resultados. É acessível a partir da página de
   Integrações, sem duplicar formulários.
3. **Fonte única de verdade**: os dados operacionais vêm das APIs públicas e
   das tabelas de produtos/pedidos existentes; a configuração técnica vive em
   `system_settings` (`site.*`) e só é acessível a administradores
   (`require_admin`). O renderer nunca recebe segredo.
4. **Sem segredo compartilhado**: o site é same-origin com o backend. Não há
   token de integração a distribuir ao navegador; qualquer credencial futura
   deve permanecer exclusivamente no backend. A URL pública é validada
   (http/https, sem credenciais/query/fragmento, sem destinos link-local ou
   metadados) e o teste de conexão não segue redirecionamentos.
5. **Dados comerciais**: catálogo vazio é exibido como vazio, sem exemplos ou
   valores fictícios. P45 continua bloqueado para novas vendas pela regra
   `commerce.blocked_product_terms` já aplicada pelo catálogo público e pelo
   checkout.

## Consequências

- Operadores encontram a operação do site no menu próprio; a configuração
  técnica não se mistura com catálogo/pedidos.
- Nenhuma migração de banco é necessária: as chaves `site.*` são criadas sob
  demanda em `system_settings`.
- O teste de conexão depende da URL ser alcançável pelo backend; quando não
  configurada, responde 422 com instrução objetiva.
- Itens fora do escopo atual (banners, CMS, webhooks) só devem ser
  adicionados quando houver API real e necessidade comprovada.
