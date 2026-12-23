# GASFLOW — Auditoria Técnica e Arquitetural do Fleetbase

**Data da auditoria:** 23/12/2026
**Repositório:** `matheusvinicius1406-cpu/GasFlow` (`main`, HEAD `fa879d3`)
**Escopo:** estado do repositório, estado do ambiente local/Home Server e
documentação oficial atual do Fleetbase.
**Restrições cumpridas:** nenhuma instalação, container, banco, configuração ou
dependência foi criada/alterada. Auditoria somente leitura.

---

## 1. Resumo executivo

- **O Fleetbase não está implementado, instalado nem integrado ao GasFlow.**
  Não existe código, dependência, migration, serviço, container, imagem,
  rede, webhook ou configuração do Fleetbase no repositório nem no ambiente
  auditado.
- As únicas referências são **documentos históricos de pesquisa**:
  - `docs/routing/fleet-open-source-gasflow.md` (pesquisa de 15/12/2026);
  - `docs/reports/finalizacao-gasflow-2026/dispatch-fleet/07-LICENCAS-OPEN-SOURCE.md`;
  - `docs/driver-pro/RELATORIO-APRIMORAMENTO-DRIVER.md`;
  - `docs/driver-pro/LICENSE-INVENTORY.md`.
- O Fleetbase é uma plataforma **Laravel/PHP + Ember.js + MySQL 8 + Redis +
  SocketCluster + storage S3**, com módulos Fleet-Ops, Storefront, Pallet,
  Ledger e Customer Portal, licenciada em **AGPL-3.0** com licença comercial
  dual (fonte oficial, consultada em 23/12/2026).
- **Recomendação: NÃO adotar o Fleetbase.** Manter o GasFlow independente,
  com o backend FastAPI como autoridade única. Usar o Fleetbase apenas como
  **referência conceitual** de produto (workflows configuráveis por pedido,
  configurações de pedido, orquestrador em fases, portal do cliente). Não há
  integração a fazer no estado atual.

---

## 2. Estado encontrado no repositório

| Verificação | Resultado (23/12/2026) |
|---|---|
| Arquivos com `fleetbase` (código, config, compose, migration, teste, ci) | **0**. Só 4 documentos de pesquisa citados no resumo |
| Dependências Fleetbase em `backend/`, `frontend/`, `mobile/`, `desktop/`, `whatsapp/`, `agent/` | Nenhuma |
| Dockerfiles/Compose com serviço Fleetbase | Nenhum (serviços: postgres, redis, backend, frontend, whatsapp, caddy, prometheus, alertmanager, grafana) |
| Migrations Alembic relacionadas | Nenhuma |
| Variáveis `.env.example` / `.env.production.example` | Nenhuma |
| Workflows `.github/workflows` | Nenhum |
| SDKs, webhooks, rotas `/fleet-ops`, `/v1` do Fleetbase | Nenhum |
| Diretórios `fleetbase/`, `fleetops/`, `api/extensions` | Nenhum |

**Conclusão do repositório:** o Fleetbase existe apenas como estudo
comparativo documental. Não há experimento de código, e não há dívida técnica
de Fleetbase a manter ou remover.

---

## 3. Estado encontrado no ambiente

Auditoria local (Home Server em `gasflow-home-server`):

| Verificação | Resultado |
|---|---|
| Containers ativos (`docker ps -a`) | `gasflow-caddy`, `gasflow-backend`, `gasflow-frontend`, `gasflow-whatsapp`, `gasflow-postgres`, `gasflow-redis` (todos healthy). Nenhum `fleetbase-*` |
| Imagens locais com `fleet` | Nenhuma |
| Redes Docker | `bridge`, `gasflow-home-server_edge`, `gasflow-home-server_internal`, `host`, `none` |
| Compose de produção | `postgres`, `redis`, `backend`, `frontend`, `whatsapp` + observabilidade opcional (`observability`) |
| Compose Home Server | overlay `frontend` + `caddy` e volumes |
| Hardware disponível | ~12,7 GB de RAM total, Docker 29.10.2 / Compose v5.8.1 |
| Backend/autoridade | FastAPI + PostgreSQL 16 + Redis 7, tenant oficial `default` |

**Conclusão do ambiente:** nada do Fleetbase está instalado ou rodando. O
Home Server já opera com o orçamento de memória definido pelo compose
(~4 GB para o core + observabilidade opcional).

---

## 4. Recursos oficiais confirmados (fontes consultadas em 23/12/2026)

As informações abaixo vêm da documentação oficial do projeto e do GitHub
`fleetbase/fleetbase`. Onde a fonte não confirma algo, está marcado como
**não confirmado**.

| Item | Estado |
|---|---|
| Última release observada | `v0.10.0` (23/12/2026, "The window UI"); antes `v0.8.3` (24/11/2026) |
| Licença | **AGPL-3.0** (open source) + **Fleetbase Commercial License (FCL)** dual |
| Uso comercial próprio (self-host, operação interna) | Permitido gratuitamente sob AGPL-3.0 |
| Serviço em rede com código modificado | Exige publicar as modificações sob AGPL-3.0 ou contratar licença comercial |
| Stack | Backend Laravel/PHP (Octane + Caddy), console Ember.js, SocketCluster (WebSocket), MySQL 8+, Redis, storage S3-compatível, SMTP, push FCM/APNs |
| API | REST JSON:API; duas superfícies: interna `int/v1` (console, Sanctum) e pública `v1` (API key Bearer/Basic); OAuth/OIDC em `oauth`/`.well-known` |
| Webhooks | Motor com assinatura HMAC, retry e logs de entrega |
| Tempo real | SocketCluster na porta `38000`, path `/socketcluster/`, canais `{tipo}.{id}` |
| Módulos oficiais | Fleet-Ops (pedidos, despacho, motoristas, veículos, rotas, rastreamento, POD), Storefront (e-commerce headless/multi-vendor), Pallet (armazém/estoque), Ledger (faturamento/pagamentos/financeiro), Customer Portal, Navigator (app do motorista React Native) |
| Recursos de Fleet-Ops | Order management, mapa ao vivo, app do motorista, gestão de frota/motoristas, trailers, Orchestrator em fases (alocação de veículo/motorista + otimização de rota), scheduler de turnos, configurações de pedido com workflows configuráveis, tabelas de preço/orçamentos |
| Infra mínima de produção (oficial) | 4 vCPU, **16 GB de RAM**, 200 GB SSD, backups externos; 2 réplicas de API, workers, scheduler, SocketCluster, MySQL 8 com 16 GB recomendados |
| Infra de desenvolvimento (oficial) | 4 CPU, 8 GB RAM, 40 GB SSD |
| Custos oficiais | Cloud: US$ 29/mês + US$ 5/mês por motorista/veículo (anual com 20% off); Gantry (instalação) US$ 699; Self-Hosted Implementation US$ 2.500 único; licença comercial sob consulta |
| Dependências externas | MySQL 8, Redis, S3/MinIO, SMTP, serviços de mapa/geocoding/rota (Google Maps/OSRM), SMS (Twilio), push (FCM/APNs) |
| Manutenção | Upgrades do core e das extensões; console e API acoplados por versão; extensões em projeto Composer separado |

### 4.1 O que é confirmado vs. não confirmado

- **Confirmado:** arquitetura, stack, licença dual, módulos oficiais, canais
  em tempo real, requisitos mínimos de produção, faixa de preço de serviços.
- **Não confirmado nesta auditoria:** número exato de estrelas/contribuintes,
  SLA de suporte, custo final da licença comercial (sob consulta), qualidade
  real de desempenho em operação pequena. Nenhum desses números foi inventado.

---

## 5. Matriz comparativa GasFlow × Fleetbase

| Recurso | GasFlow atual (comprovado) | Fleetbase (confirmado na doc oficial) | Lacuna | Recomendação |
|---|---|---|---|---|
| Pedidos | Próprio, FastAPI, preço congelado pelo servidor, idempotência, pedido público + WhatsApp + Agent + manual | Order management com order configurations e workflows configuráveis | GasFlow não tem fluxos configuráveis por tipo de pedido; Fleetbase não tem regras comerciais específicas de gás/água (P13/P45, vasilhame, fiado) | Manter GasFlow; avaliar no futuro "configuração por pedido" como ideia |
| Despacho | Central própria com recomendação, atribuição com bloqueio otimista, roteirização (OR-Tools/OSRM planejados) | Orchestrator em fases, scheduler de turnos, despacho configurável | Fleetbase é mais maduro em orquestração; GasFlow atende 1 depósito | Manter GasFlow; não integrar |
| Motoristas | Driver PRO React Native próprio, fila offline, endpoints escopados por tenant+driver, prova/foto/GPS | Navigator React Native + gestão de motoristas/frotas | Sem homologação física no GasFlow (dispositivo); Fleetbase exige infra maior | Manter GasFlow; homologação é bloqueio de dispositivo, não de software |
| Entregas | Entrega ↔ pedido integrada (idempotente, sincroniza status, estoque, financeiro), transições e reversão | Order lifecycle/POD/workflows | Empate funcional para a operação de 1 depósito; Fleetbase traz mais configuração | Manter GasFlow |
| Rastreamento | WebSocket próprio, posição do celular, replay, ETA, link público HMAC | SocketCluster em tempo real, mapa ao vivo | Fleetbase tem ecossistema de mapa mais rico, porém com custo/complexidade | Manter GasFlow; OSRM/MapLibre é a evolução própria |
| Estoque | Reserva atômica, baixa na entrega, reversão, movimentos, P45 bloqueado reversivelmente | Pallet: armazém, lotes, picking/packing, cycle counts | Pallet é WMS completo; GasFlow cobre a operação de revenda | Manter GasFlow; não há necessidade de WMS |
| Financeiro | Recebíveis, pagamentos manuais, caixa, ledger, estorno, cancelamento pós-entrega com consistência | Ledger: faturas, notas, pagamentos, carteiras, contabilidade | GasFlow é suficiente para operação atual; sem PSP contratado | Manter GasFlow; não adotar Ledger |
| Integrações | Agent próprio de scraping autorizado, credenciais cifradas, lease curto, importação com preço de origem, reprocessamento | API REST + webhooks HMAC + SDKs JS/PHP | Fleetbase teria API mais ampla, mas duplicaria o backend | Manter GasFlow; n8n (Etapa 4) cobre orquestração |
| Licença | Código próprio | AGPL-3.0 (copyleft de rede) + comercial | Adotar/modificar Fleetbase em serviço exigiria abrir modificações ou pagar licença | **Não adotar** |
| Infra | PostgreSQL + Redis + containers leves (~4 GB core) | Mínimo oficial 16 GB RAM + MySQL 8 + Redis + S3 + SocketCluster | Home Server tem ~12,7 GB totais e já roda o GasFlow | Inviável no hardware atual sem sacrifício |
| Stack de manutenção | Python/FastAPI + React/TS + React Native + Node | Laravel/PHP + Ember.js + MySQL + Node | Introduziria uma segunda stack inteira | Evitar |

---

## 6. Riscos de adotar ou integrar o Fleetbase

1. **Duas fontes de verdade:** pedidos, estoque e financeiro existiriam no
   GasFlow e no Fleetbase. Sincronização bidirecional é ponto de falha e de
   inconsistência.
2. **Licença AGPL-3.0:** qualquer modificação exposta em rede exige publicar
   o código modificado ou contratar licença comercial (preço sob consulta).
3. **Infraestrutura:** excesso de memória/CPU no Home Server de ~12,7 GB
   (mínimo oficial de produção: 16 GB, sem o GasFlow).
4. **Stack duplicada:** Laravel/PHP + Ember.js + MySQL 8 + SocketCluster
   aumentariam manutenção, segurança, backup e CI.
5. **Migração de dados e contratos:** exigiria reescrever ou intermediar
   regras comerciais de gás/água que hoje são autoridade do backend.
6. **Complexidade multiempresa:** o GasFlow é aplicação interna de uma
   empresa; multi-tenancy completo do Fleetbase é complexidade sem demanda.

---

## 7. Custos operacionais (oficiais, 23/12/2026)

| Item | Custo oficial |
|---|---|
| Auto-hospedagem AGPL-3.0 | Sem licença; custo de servidor, operação e manutenção |
| Fleetbase Cloud | US$ 29/mês + US$ 5/mês por motorista/veículo |
| Gantry (instalação assistida) | US$ 699 único + US$ 79/mês opcional |
| Self-Hosted Implementation | US$ 2.500 único |
| Licença comercial | Sob consulta (necessária para modificações proprietárias/SaaS/white-label) |

Não inclui custos de mapa/geocoding/SMS/push, que são serviços externos.

---

## 8. Dependências

- **Para adotar Fleetbase:** MySQL 8, Redis, S3-compatível, SMTP, push
  FCM/APNs, Servidor com ≥16 GB RAM (produção oficial), equipe PHP/Laravel.
- **Para o GasFlow atual:** nenhuma dependência do Fleetbase.
- **Para o n8n (Etapa 4):** é uma integração independente, já planejada via
  webhooks/API do próprio GasFlow; não requer Fleetbase.

---

## 9. Recomendação

**Decisão formal: NÃO ADOTAR o Fleetbase.**

Manter o GasFlow independente, com o backend FastAPI como autoridade única de
pedidos, estoque, entregas e financeiro. Aproveitar apenas **ideias de
produto** (sem copiar código AGPL): configurações de pedido com fluxo
configurável, orquestração em fases do despacho e um portal do cliente
evoluído a partir do acompanhamento público existente.

Justificativa resumida:

1. Não existe implementação prévia a preservar.
2. A stack e a licença introduziriam custo e risco desproporcionais para uma
   operação interna de um depósito.
3. O hardware atual não comporta o mínimo oficial de produção junto com o
   GasFlow.
4. O GasFlow já cobre o ciclo crítico (pedido → reserva → entrega → baixa →
   financeiro), com testes e regras específicas de gás/água.
5. Qualquer integração futura deve passar por decisão arquitetural formal,
   sem criar duas fontes de verdade.

---

## 10. Plano de integração (somente se aprovada em decisão futura)

Não executar agora. Se o proprietário aprovar explicitamente uma avaliação:

1. Definir o único sistema-fonte de verdade (recomendado: manter GasFlow como
   autoridade e Fleetbase, se usado, como serviço complementar somente leitura
   ou de despacho).
2. Provisionar ambiente isolado de laboratório (fora do Home Server oficial)
   com ≥16 GB RAM e separar MySQL/Redis/objeto.
3. Revisar licença (AGPL × comercial) antes de qualquer modificação.
4. Integrar apenas via API/webhooks assinados, com idempotência e sem escrita
   duplicada nos dois lados.
5. Homologar em laboratório com dados sintéticos, nunca no tenant `default`.
6. Medir custo, desempenho e manutenção antes de decidir adoção parcial.

---

## 11. Decisão e estado

| Estado | Resultado |
|---|---|
| Auditoria do repositório | **CONCLUÍDA** |
| Auditoria do ambiente | **CONCLUÍDA** |
| Auditoria externa oficial | **CONCLUÍDA** (fontes de 23/12/2026) |
| Matriz comparativa | **CONCLUÍDA** |
| Recomendação | **NÃO ADOTAR** |
| Integração iniciada | **NÃO** (proibido antes da auditoria) |
| Pendência | Nenhuma técnica; somente decisão do proprietário se quiser revisitar |
