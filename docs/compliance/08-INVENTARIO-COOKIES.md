# 08 — Inventário de Cookies e Tecnologias de Rastreamento

**Data:** 2026-12-17
**Método:** busca em `frontend/src`, `frontend/index.html`, `frontend/public`,
`mobile/src`, `desktop`, `whatsapp/src` e configuração do servidor.

## 1. Resultado da auditoria

| Tecnologia | Domínio | Fornecedor | Categoria | Finalidade | Dados tratados | Duração | Compartilhamento | Base legal | Transferência internacional |
|---|---|---|---|---|---|---|---|---|---|
| **Cookies HTTP** | — | — | — | **Nenhum cookie HTTP foi encontrado** no backend nem no frontend | — | — | — | — | — |
| `localStorage` `gasflow_token` / `gasflow_refresh_token` (chaves em `AuthProvider.tsx`) | aplicação | próprio | Estritamente necessário | Sessão autenticada do painel/Desktop | token de acesso e refresh | Até logout/expiração | Nenhum | Art. 7º, V / IX (segurança e execução) | Não |
| `localStorage` `driver_token`, `driver_id`, `driver_tenant` | aplicação | próprio | Estritamente necessário | Sessão do modo driver no painel | token/identificadores | Até logout | Nenhum | Execução de contrato/segurança | Não |
| `localStorage` `gasflow_theme` | aplicação | próprio | Preferência | Lembrar tema claro/escuro | preferência | Persistente | Nenhum | Legítimo interesse/necessário | Não |
| `localStorage` `gasflow_floating_copilot_open` (chave interna) | aplicação | próprio | Preferência | Estado aberto/fechado do copilot | preferência | Persistente | Nenhum | Necessário | Não |
| `localStorage` `gasflow.pendingSignup.*` (`pendingSignup.ts`) | aplicação | próprio | Estritamente necessário | Guardar cadastro pendente quando a loja não responde (reenvio idempotente) | nome, telefone, endereço, consentimento | Removido após envio/limpeza | Nenhum | Execução de contrato | Não |
| `AsyncStorage` `gasflow.driver.consent.v1` (Driver PRO) | app Android | próprio | Estritamente necessário | Prova local da decisão de rastreamento (data, versão, aceite/recusa) | data/versão | Persistente | Nenhum | Obrigação de segurança/transparência | Não |
| Google Fonts (`fonts.googleapis.com`, `fonts.gstatic.com`) | `fonts.googleapis.com` | Google | Recursos externos / terceiro | Tipografia (Sora/Inter) | IP, user agent, cabeçalhos HTTP | Sessão/rede | Google | Legítimo interesse/execução — **avaliar** | Sim (EUA) |
| Tiles OSM (`tile.openstreetmap.org`) | `tile.openstreetmap.org` | OpenStreetMap Foundation | Recursos externos | Renderizar mapas (painel, rastreio público) | IP, coordenadas de visualização, user agent | Sessão/logs do provedor | OSMF | Execução de contrato/legítimo interesse | Sim (Reino Unido/UE) |
| WebSocket `/ws` | próprio | — | Estritamente necessário | Atualizações em tempo real | token de sessão, eventos operacionais | Sessão | Nenhum | Segurança/execução | Não |
| Service Worker / IndexedDB / Pixels / Analytics / Ads | — | — | — | **Não encontrados** no código | — | — | — | — | — |
| Sentry/telemetria de erro | — | — | — | **Não encontrados** | — | — | — | — | — |

> `localStorage` não é cookie, mas é tecnologia de armazenamento no
> dispositivo e foi inventariado por transparência. **Não há cookies opcionais
> (analíticos/publicitários) identificados.**

## 2. Decisão sobre banner de cookies

Como **não existem cookies opcionais** (estatísticos, publicidade ou
rastreamento), **não foi criado banner de consentimento**. Criar um banner
pedindo "aceitar cookies" sem cookies opcionais seria consentimento fictício,
o que a missão proíbe. A transparência fica na Política de Cookies (rascunho
em `public/politica-de-cookies.md`) e neste inventário.

**Condição de revisão:** se no futuro for adicionado qualquer script de
analytics, pixel, mapa com SDK proprietário, chat de terceiro ou telemetria:
1. Classificar como opcional (salvo comprovação de necessidade estrita).
2. Bloquear antes da escolha (sem pré-marcação).
3. Oferecer "Aceitar todos", "Rejeitar opcionais" com destaque equivalente e
   "Configurar preferências".
4. Registrar prova da decisão (data, versão, escolha) e permitir revogação.
5. Atualizar este inventário e a Política de Cookies.

## 3. Itens para decisão do responsável

- **Google Fonts:** remover a dependência externa (auto-hospedar os arquivos
  de fonte) para eliminar a transferência de IP ao Google. Recomendado; não
  executado nesta missão porque os arquivos de fonte não estão no repositório.
  Alternativa imediata: manter e declarar na Política de Privacidade/Cookies.
- **Tiles OSM:** avaliar provedor próprio/self-hosted ou manter e declarar.
- **Tokens em `localStorage`:** ver risco em `09` e `15`. Migrar para cookie
  `HttpOnly; Secure; SameSite` exige mudança de autenticação no frontend/desktop
  e testes; recomendado como próximo ciclo.

## 4. Evidências

- Busca por `cookie`, `localStorage`, `sessionStorage`, `indexedDB`, `gtag`,
  `analytics`, `posthog`, `sentry` em `frontend/src` e `frontend/index.html`.
- `frontend/src/features/auth/AuthProvider.tsx`, `frontend/src/lib/api/client.ts`,
  `frontend/src/features/driver/*`, `frontend/src/features/public-signup/pendingSignup.ts`,
  `frontend/src/lib/theme/ThemeProvider.tsx`, `frontend/src/components/copilot/FloatingCopilot.tsx`.
- `frontend/index.html` (Google Fonts), `frontend/src/components/map/DriverMap.tsx`
  e `DeliveryHeatmap.tsx` (tiles OSM).
- `mobile/src/logic/session.ts` (consentimento em AsyncStorage).
