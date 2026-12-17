# 09 — Pendências, Riscos e Percentuais

## Percentuais separados (baseados em evidência, sem inflar)

| Dimensão | Percentual | Base objetiva |
|---|---:|---|
| **Implementação** | **92%** | Escopo funcional viável implementado em backend + frontend. Os 8% restantes: peso (kg) não existe no schema, histórico de turnos indisponível e decisão de reusar Leaflet em vez de MapLibre (sem perda funcional). |
| **Integração** | **85%** | Stack real integrada e exercitada em Docker Compose descartável (nginx + FastAPI/Alembic + PostgreSQL 16 + Redis + React) com E2E Chromium passando (2/2) e migration aplicada no PostgreSQL. Lacunas: sem clone de produção, sem merge dos branches Fleet/mobile (por instrução) e sem integração com dispositivos/GPS/WhatsApp reais. |
| **Homologação automatizada** | **85%** | Backend focado 34 passed (17 de despacho, incluindo 9 de homologação com concorrência/rollback/eventos/permissões) + migração 38/38 em SQLite isolado + PostgreSQL E2E; frontend 92 arquivos/549 testes, `tsc -b` limpo, `vite build` OK; E2E navegador real 2/2. Lacunas: suíte backend completa tem 13 falhas pré-existentes/ambientais fora do escopo, sem teste de carga, sem axe/Lighthouse e sem push websocket validado entre dois navegadores. |
| **Homologação manual** | **10%** | Nenhuma validação manual humana em dispositivo físico, 360/390px, leitor de tela ou GPS real; apenas browser automatizado headless em desktop. |

## Matriz por área

| Área | Implementação | Integração | Homolog. automatizada | Homolog. manual | Evidência / lacuna |
|---|---:|---:|---:|---:|---|
| Backend: board, viagens, desempenho, restrições de atribuição | 100% | 90% | 85% | 10% | 8 testes de integração + 9 de homologação (17) + 17 realtime; migration SQLite e PostgreSQL; falta carga e clone prod |
| Persistência transacional (atribuição, edição, auditoria, versão) | 100% | 90% | 90% | 10% | `UPDATE ... WHERE version` condicional; concorrência `[200,409]`, retry 409, rollback forçado e eventos validados; falta stress multiprocesso |
| Frontend: 4 abas da Central de Despacho | 100% | 95% | 90% | 15% | 17 RTL de `DispatchPage` + 11 realtime + 17 mapa/tracking; 549 testes na suíte; `tsc`/build; E2E real 2/2 nas 4 abas; falta 360/390 manual e auditoria a11y |
| Mapa 2D ao vivo e consistência de coordenadas | 90% | 70% | 60% | 5% | Reuso Leaflet/OSM com separação fitBounds/foco (pan/zoom não sobrescrito), testes de componente e fallback; E2E rodou sem coordenadas seedadas e sem GPS real/visual |
| Capacidade/estoque/reatribuição | 95% | 85% | 85% | 10% | Unidades reais por produto validadas em testes backend (bloqueio/liberação/estoque/capacidade, BUSY multi-paradas); E2E sem itens de pedido/estoque; kg inexistente no schema |
| Tempo real | 90% | 75% | 65% | 5% | `DELIVERY_UPDATED`/`DISPATCH_ASSIGNED`/`ROUTE_OPTIMIZED` etc. testados no barramento/bridge e invalidação RTL; sem validação multi-navegador/reconexão ao vivo |
| Segurança/permissões | 95% | 90% | 85% | 10% | VIEWER/DRIVER/CUSTOMER/401/403 testados; escopo DRIVER sem vazamento; E2E DRIVER 403 em desempenho; falta pentest/revisão externa |
| UI/UX, estados e acessibilidade responsiva | 90% | 85% | 75% | 10% | Abas por teclado/ARIA, alvos 44px, overflow contido, reduced motion, offline/stale, 403; E2E desktop; falta axe/Lighthouse e manual 360/390 |
| Licenças open source | 100% | 100% | 90% | 50% | Sem novas deps/lockfile alterado; Leaflet BSD-2/OSM com atribuição; Playwright já existente (Apache-2.0); falta revisão jurídica formal se exigida |
| Documentação e evidências | 100% | 100% | 100% | 100% | 10 documentos atualizados com comandos, resultados, falhas e limites |

### Consolidado

- **Implementação: 92%**
- **Integração: 85%**
- **Homologação automatizada: 85%**
- **Homologação manual: 10%**

## Pendências e riscos

1. **Homologação manual em navegador/mobile (360px e 390px):** validar visualmente as 4 abas, rolagem das tabelas internas, foco do mapa Leaflet, popups, alvos de 44px e leitor de tela.
2. **E2E mais profundo:** ampliar o `dispatch.spec.ts` para incluir produto/estoque/capacidade reais na atribuição, bloqueio 409 na UI, reatribuição entre dois entregadores e validação de push websocket entre dois navegadores/reconexão. O fluxo atual cobre 4 abas, atribuição, edição de viagem, equipe, desempenho e 403 do DRIVER.
3. **Migração em banco de homologação/produção:** já validada em SQLite isolado (38/38 verificações) e em PostgreSQL 16 zerado do E2E; falta aplicar em clone com volume real, com backup/rollback documentados. O downgrade é no-op intencional (coluna permanece), decisão a revisar se necessário.
4. **Peso (kg):** não há campo no schema; se o negócio exigir limite por peso, modelar pesos por produto e capacidade em kg (nova migração) — não fazer sem definição de negócio.
5. **Disponibilidade histórica:** hoje é retrato atual; histórico de turnos exigiria novo modelo de eventos/expedientes.
6. **Websocket ponta a ponta:** bridge e eventos validados em testes backend; falta validar com dois clientes reais/reconexão; o polling de 30/60s permanece como fallback.
7. **Falhas pré-existentes da suíte backend:** 13 testes falham em módulos não tocados (4 `cryptography` ausente; 2 `init_db_dialect_selection`; 6 perfis LAB/loopback; 1 benchmark de CPU >100ms). Não corrigidos nesta entrega para não alterar escopo alheio; a suíte completa não foi reexecutada do zero após a correção do teste de desempenho (escopo revalidado em 34 passed e cenário de poluição em 7 passed).
8. **Chunk principal >500 kB:** aviso de build pré-existente; pode ser otimizado com code-splitting em entrega futura, fora do escopo.
9. **Autorização de Git:** alterações estão não commitadas. Aguardar autorização explícita para commit/push/merge; não mergear os branches Fleet (`8301685`) nem mobile (`b30b6f9`).

## Conformidade com guardrails

- Sem commit, push, merge ou rebase.
- Sem `git reset --hard`, `git clean -fd`, force push, exclusão de branch ou reescrita de histórico.
- Migração nunca executada em produção; validação somente em SQLite isolado/temporário e PostgreSQL 16 descartável do Compose E2E.
- Dados de produção e demais stacks Docker preservados; apenas o ambiente E2E descartável (`gasflow-e2e-*`, volume `gasflow_e2e_postgres_data` antigo de execução anterior) foi recriado para subir a base limpa.
- Sem serviços/APIs pagas ou dependências novas.
- Sem dados de demonstração, GPS/ETA/pesos/capacidades inventados.
- Baileys e arquitetura single-tenant com três papéis internos preservados; diária padrão R$ 65 não alterada.
