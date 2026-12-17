# 15 — Avaliação de Riscos e RIPD (Relatório de Impacto)

**Data:** 2026-12-17
**Estado:** avaliação preliminar técnica. A **RIPD formal** deve ser revisada
por advogado/encarregado e mantida atualizada.

## 1. Metodologia

Risco = probabilidade × impacto para titulares e para a operação. Escala
qualitativa Baixa / Média / Alta. Controles já existentes são citados; riscos
residuais são registrados sem narrativa otimista.

## 2. Riscos identificados

| ID | Risco | Titulares | Prob. | Impacto | Nível | Controles existentes | Risco residual | Ação |
|---|---|---|---|---|---|---|---|---|
| R-01 | Acesso indevido por conta de operador sem MFA | Clientes/entregadores | Média | Alto | **Alto** | bcrypt, rate limit, RBAC, bloqueio, auditoria | Médio/Alto | Implementar MFA admin (S4); revisar sessões |
| R-02 | Roubo de token em `localStorage` via XSS | Operadores | Média | Alto | **Alto** | CSP restritiva, sanitização React, redação de logs | Médio | Migrar tokens para cookie HttpOnly/memória (S1) |
| R-03 | Vazamento de banco/backup (cópia em disco ou pasta pública) | Todos | Baixa/Média | Alto | **Alto** | Backup fora do frontend; GPG condicional; `.gitignore` | Médio | Exigir GPG no destino; revisar permissões; não usar bancos locais com dados reais como teste (S10) |
| R-04 | Rastreamento excessivo de entregadores | Entregadores | Média | Alto | **Alto** | Janela de trabalho; sem background location; 90 dias; aceite/recusa livre; notificação visível | Médio | RIPD específico; validar base legal trabalhista; avaliar necessidade de histórico x última posição; evitar uso para vigilância |
| R-05 | Envio de PII a provedores de IA | Clientes/operadores | Média | Médio/Alto | **Alto** | `AIPrivacyGuard`; modelos estritos; limite de custo; provedores padrão desligados | Médio | Revisar cobertura de todos os providers; contrato/DPA; não usar conversas para treino |
| R-06 | Exposição de dados por rota pública/IDOR | Todos | Baixa | Alto | Médio | `tenant_id`, tokens opacos no rastreio, testes cross-tenant/auth | Baixo/Médio | Manter testes; revisar novos endpoints |
| R-07 | Credenciais de serviço/segredos vazados no repo ou logs | Operação | Baixa | Alto | Médio | Redação de logs; `.gitignore`; credenciais com escopo e rotação | Baixo/Médio | Continuar higiene; rotação periódica |
| R-08 | Sessão/refresh sem expiração ou sem revogação | Usuários | Baixa | Médio | Médio | TTL, rotação, revogação, detecção de reuso | Baixo | Revisar TTLs |
| R-09 | Retenção excessiva (logs, leads, IA, geocode, auditoria) | Todos | Média | Médio | **Médio** | Algumas rotinas (localização, WhatsApp) | Médio | Definir e implementar prazos (ver `07`) |
| R-10 | Descarte inseguro em dispositivo perdedor (Desktop/WhatsApp SQLite sem criptografia) | Todos | Baixa/Média | Médio/Alto | Médio | `allowBackup=false` no Android; Keystore mobile | Médio | Criptografia em repouso/volume; bloqueio de tela; política de dispositivo |
| R-11 | Transferência internacional sem mecanismo formalizado | Todos | Média | Médio | **Médio** | Documentação (`14`), guard de PII | Médio | Formalizar mecanismo (Res. 19/2024) |
| R-12 | Canal WhatsApp não oficial (Baileys) bloqueado/instável | Operação/clientes | Alta | Médio | Médio | Anti-ban, quiet hours, caps, fallback Cloud API previsto | Médio | Manter caminho oficial; informar risco |
| R-13 | Exposição de IP a terceiros (Google Fonts, tiles OSM) | Visitantes | Alta | Baixo | Baixo/Médio | Sem cookies/analytics | Baixo | Auto-hospedar fontes/tiles |
| R-14 | Falha de backup/restauração | Operação | Baixa | Alto | Médio | Scripts, verify, restore drill, monitoramento | Baixo/Médio | Testes periódicos de restauração; registrar |
| R-15 | Uso de dados de desempenho para decisão automatizada | Entregadores | Baixa | Médio | Médio | Não localizada decisão exclusivamente automatizada no código | Baixo | Se implementar, avaliar art. 20 e revisão humana |
| R-16 | Dados reais em ambiente de desenvolvimento | Clientes | Média | Médio | Médio | `conftest.py` isola testes; mas `backend/gasflow.db` local tem 8.585 clientes | Médio | Sanitizar/remover base de dev do disco de trabalho; não copiar para E2E |

## 3. Necessidade de RIPD

| Tratamento | RIPD recomendado? | Motivo |
|---|---|---|
| Geolocalização e monitoramento de entregadores | **Sim** | Dado de trabalhador, coleta contínua, risco a direitos e possível desequilíbrio |
| Compartilhamento com IA externa | **Sim, avaliação específica** | Texto de conversas, transferência internacional |
| Dados financeiros/identificadores (`holder_document`, `document`) | Avaliação | Alto risco; validar necessidade/minimização |
| Restante do CRM/entrega | Avaliação simplificada | Tratamento comum, mas em larga escala |

## 4. Conteúdo mínimo da RIPD (a formalizar)

1. Descrição do tratamento (finalidade, dados, titulares, volume, retenção).
2. Base legal e necessidade/proporcionalidade.
3. Fluxo de dados e terceiros.
4. Riscos (tabela acima) e medidas de mitigação.
5. Salvaguardas e direitos dos titulares.
6. Parecer do encarregado/advogado e aprovação do responsável.

## 4.1 Atualização 2026-12-17 (segunda etapa)

- R-01/R-04 (exposição de bases/credenciais): ACL restrita aplicada nas bases
  SQLite locais e redação de PII reforçada nos logs; OneDrive e criptografia de
  disco continuam em aberto.
- R-07 (segredos em logs): CPF, telefone, e-mail, coordenadas e cabeçalhos
  `Authorization`/`X-GasFlow-Key` passam a ser redigidos (15 testes).
- R-10 (SQLite sem criptografia): permanece; BitLocker do disco está desligado.
- R-14 (backup): GPG obrigatório no `backup-ssd.sh`; cifra/decifra/restauração
  de SQLite sintético testadas em lab. Restauração completa do host continua
  pendente.
- R-16 (dados reais em dev): bases preservadas por regra; acessos restritos e
  transição para fora do OneDrive documentada. Ainda há 8.585 clientes/8.590
  contatos no disco de trabalho.
- Riscos novos/confirmados: cleartext Android corrigido em release, mas a CA
  interna do Home Server ainda precisa ser empacotada/testada no S10;
  tokens do painel seguem em `localStorage` (S1); MFA admin ausente (S4).

## 5. Conclusão preliminar

O GasFlow já possui vários controles técnicos reais (isolamento por tenant,
RBAC, bcrypt, rotação de refresh, redação de logs, retenção de localização,
anonimização de cliente, guard de PII em IA). Porém **não há conformidade
integral**: faltam MFA, proteção de tokens em repouso no navegador, definição
de prazos de retenção, mecanismo formal de transferência internacional,
canal/encarregado definidos, RIPD formal de GPS e ajustes de banco/criptografia.
Ver percentuais no relatório final.
