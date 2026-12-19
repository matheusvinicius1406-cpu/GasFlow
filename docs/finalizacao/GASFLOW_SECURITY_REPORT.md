# GASFLOW — Relatório de Segurança (Onda 1, 19/12/2026)

Estado: implementado em PRs, aguardando CI/revisão. Nada homologado em ambiente real.

## Corrigido nesta onda
- Relay: `/health` sem tenant_ids, compare_digest, token fora da query, rotação (PR #104); credencial HMAC por entregador em dual-accept (PR #105).
- Contexto empresarial fail-closed; fim do fallback silencioso para `default`; platform-admin desacoplado (PR #105).
- Hash SHA-256 de token de sessão no banco, upgrade transparente (PR #105).
- CSP enforce nginx+Vercel, headers em /assets/, QR sem dangerouslySetInnerHTML (PR #104).
- OTA mobile: SHA-256 obrigatório/verificado, anti-downgrade (PR #106).
- `.gitignore` de segredos genéricos com exceções explícitas (PR #104).
- Compose dev/e2e/osrm em loopback (PR #107).

## Bloqueado / residual
- Workflows: gitleaks, gate :latest, permissions/timeouts prontos mas NÃO ativos — integração sem permissão Workflows: Read and write (403). Varredura de histórico de segredos segue pendente.
- Relay: achado só fecha após mobile enviar token assinado, desligar legado e rotacionar token do APK.
- Tokens web em localStorage: caminho por cookie httpOnly pronto atrás de flag desligada; falta backend emitir cookie + CSRF.
- Sessões WhatsApp (Baileys), IA multi-provider e alertas externos: sem credenciais/acesso — homologação bloqueada, não fingida.
