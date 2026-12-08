# Matriz de Integrações — Viabilidade Técnica

Consultas feitas em **2026-12-06** na documentação oficial. Datas e links
registrados para auditoria futura.

## Resumo

| Integração | Publicar conteúdo | Gerir anúncios | Requisito crítico | Complexidade |
|---|---|---|---|---|
| Instagram (profissional) | Sim (Feed, Reels, Stories) | Não | App Review + conta profissional | Alta |
| Facebook Pages | Sim (posts, Reels) | Não | `pages_manage_posts`, Page token | Média |
| Meta Marketing API | Não | Sim | `ads_management` + Full Access | Alta |
| Google Ads API | Não | Sim | Developer token + acesso Standard | Alta |
| TikTok Business API | Sim (vídeo) | Sim | Aplicação no programa | Alta (fase futura) |

---

## 1. Instagram Platform — publicação

| Item | Detalhe |
|---|---|
| Fluxo | `POST /<IG_ID>/media` (container) → `POST /<IG_ID>/media_publish` |
| Tipos | Feed (imagem/vídeo/carrossel), Reels, Stories |
| Permissões | `instagram_basic`, `instagram_content_publish`; com Facebook Login também `pages_read_engagement`; via Business Manager pode exigir `ads_management`, `ads_read` |
| Conta | Instagram **profissional** (business/creator); com Facebook Login, vinculada a uma Página |
| Mídia | Precisa estar em **servidor público** no momento da publicação |
| Rate limit | **100 posts publicados via API por 24h** (carrossel conta como 1); consulta em `GET /<IG_ID>/content_publishing_limit` |
| Reels (Facebook Page) | **30 posts/24h** via `POST /{page_id}/video_reels` |
| Acesso | Standard (só contas próprias) ou Advanced (App Review + Business Verification) |
| Bloqueios | Page Publishing Authorization (PPA) impede publicação até ser concluída |
| Tokens | Curto (~1–2h) → longo (~60 dias); system user token pode ser "Never" |
| Custos | Sem taxa de API; mídia é do cliente |

Fontes: developers.facebook.com/documentation/instagram-platform/content-publishing;
.../instagram-platform/overview; .../instagram-platform/app-review;
.../video-api/guides/reels-publishing.

## 2. Facebook Pages — publicação

| Item | Detalhe |
|---|---|
| Permissões | `pages_show_list`, `pages_read_engagement`, `pages_manage_posts` |
| Token | Page access token |
| Tipos | Post de texto/link/imagem/vídeo, Reels |
| Limites | Rate limits por Página/app; Reels 30/24h |
| Acesso | Página própria: Standard; múltiplos clientes: Advanced + Tech Provider verification |

## 3. Meta Marketing API — anúncios

| Item | Detalhe |
|---|---|
| Permissões | `ads_read`, `ads_management`, `business_management` (todas obrigatórias nos use cases) |
| Acesso | **Limited** (default, para desenvolvimento) vs **Full** (App Review; qualificação reduzida para 500 chamadas em 15 dias) |
| Rate limit | ~100 QPS por app+conta em mutações de campaign/adset/ad; limite padrão por conta |
| Operações | Criar/editar/pausar campanhas, adsets, ads, orçamento, públicos, relatórios |
| Requisitos | App Review, Business Verification, Access Verification como Tech Provider quando serve outras empresas |
| Tokens | Long-lived (~60 dias) ou system user (sem expiração) — guardar criptografado e rotacionar |
| Custos | Sem taxa; o gasto é a mídia do cliente |

Fontes: developers.facebook.com/documentation/ads-commerce/marketing-api/overview;
.../get-started/authorization; .../overview/rate-limiting;
.../development/access-verification.

## 4. Google Ads API

| Item | Detalhe |
|---|---|
| Acesso | Test → Explorer → Basic → Standard |
| Limite | Test/Explorer/Basic: 15.000 operações/dia (Explorer: 2.880 em produção); Standard ilimitado |
| Aprovação | Developer token + revisão; Standard ~10 dias úteis |
| Uso | Campanhas, orçamento, conversões, relatórios |
| Custos | Sem taxa de API; mídia é do cliente |
| Complexidade | Alta: GAQL, hierarquia de recursos, versionamento frequente |

Fonte: developers.google.com/google-ads/api/docs/api-policy/access-levels
(atualizado 2026-12-02).

## 5. TikTok Business API

| Item | Detalhe |
|---|---|
| Acesso | Programa de parceiros/aplicação; requisitos comerciais próprios |
| Uso | Publicação de vídeo e gestão de anúncios |
| Fase | **Futura (M7)**; não iniciar sem validação de demanda |
| Observação | Condições e limites mudam com frequência; confirmar na contratação |

Fonte: developers.tiktok.com (Business API) — consultar no início do M7.

---

## 6. O que é gratuito vs. pago

| Item | Gratuito | Pago / exige aprovação |
|---|---|---|
| Meta Graph/Marketing API | Licença | Mídia; App Review e verificação |
| Google Ads API | Licença | Mídia; developer token/aprovação |
| Armazenamento de mídia | — | Storage/transferência |
| IA | — | Tokens do provider escolhido |

## 7. Restrições que o produto deve respeitar

1. **Nunca** automatizar login/senha de rede social; somente OAuth oficial.
2. **Nunca** burlar limites (100 posts/24h IG, 30 Reels/24h Page).
3. Publicação em massa fora das APIs oficiais viola termos.
4. Stories: suporte e parâmetros mudam; validar por versão da API.
5. Mídia precisa de URL pública — prever storage com expiração.
6. Toda ação com gasto exige autorização e teto.
