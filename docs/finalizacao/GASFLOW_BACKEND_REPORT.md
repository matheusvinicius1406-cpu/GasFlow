# GASFLOW — Relatório de Backend e Banco (Onda 1, 19/12/2026)

## Backend
- Contexto canônico de uma empresa fail-closed; mapa em MAPA-CONTEXTO-EMPRESA.md (PR #105).
- `_reorg_cleanup` destrutivo fora do boot automático: só com GASFLOW_REORG_CLEANUP_V4=1, marcador ilegível não apaga (PR #104).
- Dinheiro Decimal na borda da API, ROUND_HALF_UP, contrato JSON numérico preservado (PR #107).
- `cryptography` declarada em constraints; pin exato pendente via pip freeze da imagem.
- God files não fatiados nesta rodada: candidatos e plano no dependency audit / relatório da frente D/E. Fatiar exige suíte verde entre extrações.

## Banco
- Nenhuma migration destrutiva; tabelas/colunas multi-tenant preservadas.
- Token de sessão com hash e upgrade transparente da linha legada (PR #105).
- Restore real de backup: BLOQUEADO sem Home Server — não comprovado.
- Colunas legadas float e agregações float em dashboard: resíduo documentado, onda própria com migração planejada.
