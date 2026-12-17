# 07 — Política de Retenção e Descarte

**Data:** 2026-12-17

## 1. Regras já implementadas (com evidência)

| Dado | Regra atual | Onde | Estado |
|---|---|---|---|
| Histórico de localização do entregador (`driver_location_history`) | Apagar posições com mais de **90 dias** | `application/delivery/driver_location_service.py` (`RETENTION_DAYS=90`, `purge_old_locations`), chamado no boot em `main.py` | ⚠️ Só roda no boot; **sem agendador periódico** (se o servidor não reiniciar, não expurga). Recomendação: cron diário + teste. |
| Última posição (`driver_locations`) | Upsert por entregador | `delivery_persistence_repository.py` | Sem expurgo automático; posição antiga permanece se o entregador parar de enviar. Definir expurgo (ex.: 7 dias sem atualização). |
| Conversas/mensagens WhatsApp | Retenção configurável, default **7 dias** (`WHATSAPP_RETENTION_DAYS`) | `application/whatsapp/retention_service.py`, `backup_ops.py` | ✅ serviço + endpoints admin de retenção; confirmar agendamento no host |
| Histórico de entregas | `purge_history_older_than(days=90)` existe | `delivery_persistence_repository.py` | ⚠️ verificar se está agendado; comprovantes legais podem exigir prazo maior |
| Dados de cliente | Anonimização sob solicitação (LGPD) preservando pedidos/fiscal | `application/lgpd/use_cases.py` | ✅ |
| Backups | Rotação gerenciada pelos scripts do host | `deploy/home-server/backup-*.sh` | Ver `19` |
| Expurgo do SQLite de dev/Desktop | Backups automáticos até 5 cópias (`init_db.py`) | `backend/app/infrastructure/database/init_db.py` | ✅ |

## 2. Regras que precisam ser definidas (lacunas)

| Dado | Situação | Recomendação |
|---|---|---|
| Logs de aplicação (com IP) | Sem rotação/retenção definida no código | Definir retenção curta (ex.: 30 dias) em produção, rotação no Docker/host e documentar |
| `auth_audit_log` | Sem prazo | Definir prazo por finalidade (segurança/defesa); manter mínimo de 5 anos apenas para registros de incidentes (Res. 15/2024) |
| `ai_messages` / `ai_conversations` | Config `AI_HISTORY_RETENTION_DAYS=30` existe, mas não foi localizada rotina de expurgo | Implementar rotina ou documentar expurgo manual |
| `site_leads` | Sem retenção | Definir prazo (ex.: 12 meses sem contato) e rotina |
| `geocode_cache` | Sem prazo | Cache de rua: validar necessidade; pode ser regenerado |
| Pedidos/pagamentos/recebíveis | Sem prazo definido | **Não apagar** antes de confirmar prazo fiscal/contratual com contabilidade/jurídico |
| Comprovantes (fotos/assinaturas) | Sem prazo | Validar com jurídico; vincular à prescrição consumerista/civil aplicável |
| Sessões/refresh tokens | TTL configurado; revogação implementada | Expurgo de registros expirados/revogados após prazo curto |
| `whatsapp` SQLite: contatos/listas/preferências | Sem prazo | Manter preferências de opt-out pelo tempo necessário; limpar inativos com rotina |
| `raw_payload` de mensagens | Parte da conversa | Já coberto pela retenção de conversas; confirmar anonimização/limpeza |
| Contas de usuários desativados | Sem fluxo de expurgo | Anonimizar dados pessoais após desligamento, preservando auditoria mínima |
| Dispositivo do entregador (fila offline, cache de comprovante) | Persistência local | Limpar no logout/expiração; cache de comprovante é temporário (`cache/proofs`) |

## 3. Princípios de descarte

1. **Não apagar** dados fiscais, comerciais, contratuais ou necessários ao
   exercício regular de direitos antes de validação legal.
2. Preferir **anonimização irreversível** quando a integridade referencial ou a
   obrigação legal impede a eliminação (modelo já usado no cliente: mantém
   `codigo`, itens e valores; remove PII).
3. Descarte de mídia/backup deve ser seguro (remoção lógica + expiração;
   descarte físico do SSD conforme procedimento do host).
4. Toda exclusão/anonimização gera registro em `auth_audit_log` sem copiar PII.
5. Não guardar dados "por precaução" sem finalidade e prazo.

## 4. Procedimento de exclusão/anonimização

- **Cliente:** endpoint `DELETE /clients/{codigo}/data` (permissão `customer.*`)
  chama `EraseClientDataUseCase`: anonimiza cliente, conversas/mensagens,
  endereços de pedidos/entregas/paradas, automações, leads, indicações, PIX,
  payloads de impressão e dados brutos importados; preserva pedidos, itens,
  valores e pagamentos/recebíveis. Idempotente, com auditoria `LGPD_ERASED`.
- **Demais titulares (entregador, lead, usuário):** não há caso de uso
  específico nesta fase — atendimento manual documentado em
  `internal/procedimentos/atendimento-titular.md`.
- **Verificação:** testes em `backend/tests/test_lgpd.py`.
