# GASFLOW — Relatório de Integração (Onda 1, 19/12/2026)

## PRs da onda
- #104 fix/hardening-onda-1 → main: relay, backend gate, CSP/QR, gitignore, estado/plano.
- #105 fix/onda1-b-backend-critico → fix/hardening-onda-1 (empilhado): contexto fail-closed, hash de sessão, credencial relay.
- #106 fix/onda1-c-aplicacoes → main: OTA SHA-256, code-splitting, cookie atrás de flag.
- #107 fix/onda1-d-financeiro-qualidade → main: Decimal na borda, compose loopback, dependency audit.

## Estado
Implementado e testado localmente no viável (py_compile, stub-tests, node --test mobile 63/63). CI dos PRs é a prova principal; status da CI não é legível pela integração (403) — nenhum merge feito sem CI verde comprovada ou revisão do dono.
Workflows (Onda A) bloqueados por permissão do app GitHub; patches prontos para aplicação manual.
Homologações externas bloqueadas: Home Server, restore, Galaxy S10, IA com credenciais, WhatsApp real, alerta externo com entrega real.
