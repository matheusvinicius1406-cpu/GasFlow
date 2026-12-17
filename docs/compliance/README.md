# Conformidade — LGPD, Privacidade, Segurança e Governança (GasFlow)

**Data-base:** 2026-12-17
**Estado:** documentação interna de trabalho + rascunhos públicos **NÃO publicados**
**Escopo:** repositório `GasFlow` (backend FastAPI, frontend React, Desktop Electron, Driver PRO Android, serviço WhatsApp Baileys, agente de impressão, relay).

## Como ler esta pasta

| Pasta | Conteúdo | Público? |
|---|---|---|
| `docs/compliance/*.md` | 21 documentos internos de governança, inventário, controle e plano | Não |
| `docs/compliance/public/` | Rascunhos de Política de Privacidade, Cookies, Termos e Avisos | **Não publicar ainda** |
| `docs/compliance/internal/` | Procedimentos, matrizes, modelos e evidências | Não |

## Regra de publicação (bloqueio obrigatório)

Os documentos em `public/` estão em **rascunho**. Eles contêm marcadores
`[PENDENTE DE CONFIRMAÇÃO PELO RESPONSÁVEL]` para dados que não existem no
repositório (razão social, CNPJ, endereço, e-mail/telefone de contato,
encarregado). Por isso:

1. **Não publique** nenhum documento de `public/` no frontend, site ou app.
2. **Não crie links** para esses documentos na interface pública até a Fase H.
3. Só publique após: preencher os marcadores, revisar com advogado, registrar
   versão e data e aprovar pelo representante legal.

O repositório não contém identidade jurídica da empresa. Nada foi inventado.

## Evidência

Cada controle técnico tem evidência em código, teste ou documento interno.
O relatório consolidado fica em
[RELATORIO-FINAL-GOVERNANCA-E-PRIVACIDADE.md](RELATORIO-FINAL-GOVERNANCA-E-PRIVACIDADE.md).

## O que foi alterado nesta missão (resumo)

- Consentimento de GPS do Driver PRO: agora **aceitar ou recusar** de forma
  livre; recusar não bloqueia o app e **não inicia** o rastreamento. O texto do
  consentimento foi corrigido para refletir o serviço em primeiro plano com
  notificação visível.
- Cadastro público por convite: o checkbox deixou de ser "autorizo" genérico e
  passou a ser declaração de ciência do Aviso de Privacidade; a prova (versão,
  canal, data) fica em `auth_audit_log` sem PII.
- Banco E2E renomeado para `gasflow_e2e_core` (convenção da missão).
- Arquivo SQLite do serviço WhatsApp passa a aceitar `WA_DB_PATH` e usa nome
  canônico `gasflow_whatsapp.sqlite3` em instalação nova; instalação legada com
  `app.db` continua funcionando até a transição documentada.
- Nenhum banco de produção foi renomeado, apagado ou migrado.

## Segunda etapa (2026-12-17) — correções de segurança e dados

Ver [RELATORIO-CORRECOES-SEGURANCA-E-DADOS.md](RELATORIO-CORRECOES-SEGURANCA-E-DADOS.md):
ACL restrita nas bases locais, seleção segura do banco WhatsApp com 11 testes,
ciência do Aviso de Privacidade na mesma transação do cadastro, redação de PII
nos logs, Android sem cleartext em release, backup com GPG obrigatório, script
de roles PostgreSQL e export/erase de leads e entregadores.
