# GASFLOW — Plano Mestre de Execução (Ultimate Engineering)

**Base:** `GASFLOW_CURRENT_STATE.md` (Fase Zero, HEAD `fa395a2`) · **Regra:** uma empresa, não SaaS; qualidade máxima, complexidade mínima, dependência só justificada, teste com evidência.

## Onda 1 — Hardening de borda e publicação (P0/P1, esta rodada)

Branch `fix/hardening-onda-1`, PR para a `main`, sem merge sem o dono.

1. **Relay:** `/health` sem tenant_ids; comparação de token constant-time; token de WebSocket fora da query se compatível; teste cobrindo.
2. **Publicação:** `:latest` só com gate de CI/Trivy; Trivy sem esconder imagens (`if: always()`/matrix).
3. **Workflows:** `permissions:` mínimas e `timeout-minutes` em todos.
4. **Painel:** CSP + headers de segurança nos dois deploys (nginx e Vercel), calibrados pelo que o app realmente carrega; QR sem `dangerouslySetInnerHTML` se houver caminho simples sem biblioteca nova.
5. **Backend:** `_reorg_cleanup` fora do boot automático (flag explícita desligada por padrão ou remoção do boot); `cryptography` em constraints na versão já usada.
6. **Segredos:** `.gitignore` cobrindo `.env.*`/`*.key`/`*.pem`/`*.keystore` com exceções explícitas dos arquivos versionados de propósito; gitleaks na CI com histórico completo.

Prova: CI do PR. O que a CI não cobrir fica declarado no PR.

## Onda 2 — Contexto empresarial canônico e sessão (P0/P1)

1. Mapa completo do multi-tenant atual (nascimento, resolução, filtro) e desenho do contexto canônico de uma empresa: impossível selecionar outro contexto, fim do default silencioso (falhar alto), platform-admin desacoplado do `default`. Sem migration destrutiva; compatibilidade com dados existentes.
2. Hash do token de sessão no banco; refresh token web em cookie httpOnly.
3. Canal externo de alerta no Alertmanager (maior retorno; teste real exige Home Server — BLOQUEADO até acesso).
4. `apk_sha256` obrigatório e verificado no auto-update mobile.
5. Dinheiro como `Decimal`/centavos na borda dos schemas, com testes de arredondamento.
6. Compose de dev em loopback; actions pinadas por SHA; imagens por digest.

## Onda 3 — Manutenibilidade e performance (P2 de alto retorno)

1. Code-splitting por rota no painel.
2. God files fatiados por responsabilidade (backend e `wired.tsx`), incremental e testado.
3. Desktop: fonte TypeScript real, `strict:true`, parar de versionar `dist/`, remover código morto de IA e `agent/debug2.ts`.
4. CI para relay/server-app/deploy; dependabot completo; Node alinhado; cache de Gradle.
5. Evidências binárias de `docs/` fora do Git (preservando localização alternativa validada).

## Bloqueado por acesso (não fingir)

- Homologação física no Galaxy S10 (login, entrega, GPS, câmera, QR, offline, update).
- Restore real de backup em ambiente isolado e medição de RPO/RTO.
- Canal externo de alerta com entrega real testada.
- Homologação IA multi-provider com credenciais reais (fallback, 402/429, custo, visão) — sem credencial, só revisão de código e testes com mock declarado.
- Descoberta dinâmica de servidor validada na rede real do Home Server.
- Assinatura Authenticode do instalador desktop (exige certificado do dono).

## Critério de avanço

Cada onda só fecha com: diff revisado, testes pertinentes executados (CI do PR ou local declarado), evidência registrada e pendências honestas. IMPLEMENTADO ≠ HOMOLOGADO.
