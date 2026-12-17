# Matriz de Risco (resumo operacional)

| ID | Risco | Nível | Dono sugerido | Status | Prazo alvo |
|---|---|---|---|---|---|
| R-01 | Acesso admin sem MFA | Alto | Responsável técnico | Aberto | Próximo ciclo |
| R-02 | Tokens em `localStorage` (XSS) | Alto | Frontend/Backend | Aberto | Próximo ciclo |
| R-03 | Backup sem GPG obrigatório | Alto | Operação | Aberto | Antes de produção/auditoria |
| R-04 | Rastreamento de entregador (RIPD/base legal) | Alto | Jurídico + Responsável | Em análise | Antes de revisão jurídica |
| R-05 | PII em provedores de IA | Alto | Jurídico + Backend | Parcial (guard) | Contratos/DPA |
| R-06 | Exposição por rota/IDOR | Médio | Backend | Monitorado (testes) | Contínuo |
| R-07 | Segredos vazados | Médio | Todos | Monitorado | Contínuo |
| R-09 | Retenção sem prazo (logs/leads/IA/auditoria) | Médio | Responsável técnico | Aberto | Definir política |
| R-10 | SQLite sem criptografia em repouso | Médio | Desktop/WhatsApp | Aberto | Avaliar |
| R-11 | Transferência internacional sem mecanismo | Médio | Jurídico | Aberto | Antes de publicar política |
| R-16 | Dados reais em dev | Médio | Desenvolvimento | Aberto | Remover/sanitizar base local |

Ver detalhamento em `../../15-AVALIACAO-RISCOS-RIPD.md`.
